"""Compile / run / layout / EDGECASE routes.

/compile (C-06) and /layout (C-03) call into core and register compiled programs in the Workspace so
the AI routes can ground on them. /edgecase/run (E-05) runs only adapters that `guard.runnable`
allows and registers the run (add_run) so /api/ai/explain can explain its discrepancies.
/run compiles the bundle and executes it on the C-07 interpreter; it registers the program and the
trace so /api/ai/explain can ground on them (trace_id). The "gnucobol" executor has no trace emitter
yet, so it answers 501.
"""

from __future__ import annotations

import logging
import time
import uuid
from pathlib import PurePosixPath

from fastapi import APIRouter
from pydantic import Field

from cobolstudio.ai.cache import ResponseCache
from cobolstudio.ai.code_analyst import CacheMissError
from cobolstudio.ai.config import MissingApiKeyError
from cobolstudio.ai.failure_analyst import FailureAnalyst
from cobolstudio.ai.llm import AiOutputError, AiUpstreamError
from cobolstudio.ai.ratelimit import AiRateLimitedError
from cobolstudio.ai.tools import GroundingContext, ToolError
from cobolstudio.contracts.api import (
    CompileRequest,
    EdgecaseRunRequest,
    LayoutRequest,
    LayoutResponse,
    RunRequest,
    RunResponse,
    SourceBundle,
)
from cobolstudio.contracts.common import Diagnostic, Strict
from cobolstudio.contracts.edgecase import EdgecaseRun, Mapping, TestCase
from cobolstudio.contracts.ir import CompileResult
from cobolstudio.core.compiler import compile_bundle, record_layouts
from cobolstudio.core.interpreter import run as interpret
from cobolstudio.edgecase.adapters import _pack, check_inputs
from cobolstudio.edgecase.generator import generate
from cobolstudio.edgecase.runner import RunBudgetExceeded
from cobolstudio.edgecase.runner import run as run_edgecase

from .errors import ApiException
from .guard import REPO, runnable
from .routes_ai import Client, Config, Space
from .state import Workspace

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)

UNDEFINED_NAME = "CS3010"
MAX_AI_CASES = 10
RUN_BUDGET_S = 120
# Every step is a trace event: 100k steps is ~2.5 s and a ~23 MB response, 1M is ~25 s and ~230 MB.
# The contract allows 5M; the server refuses more than this so one request cannot exhaust memory.
MAX_RUN_STEPS = 200_000
COPYBOOK_SUFFIXES = {".cpy", ".copy"}


def _not_ready(what: str, task: str) -> ApiException:
    return ApiException(501, "NOT_IMPLEMENTED", f"{what} is not available yet ({task} has not landed)")


def _compile_and_register(source: SourceBundle, space: Workspace) -> CompileResult:
    """Register every compile, failed ones too, so /api/ai/explain can explain error diagnostics.

    A failed compile has no IR and so no PROGRAM-ID: it is registered under the main file's stem
    (LOANCALC.cbl -> LOANCALC), which is the PROGRAM-ID by convention.
    """
    result = compile_bundle(source)
    stem = PurePosixPath(source.main).stem.upper()
    space.register_program(result.program, source.files, result.diagnostics, program_id=stem)
    return result


@router.post("/compile", response_model=CompileResult)
def compile_source(req: CompileRequest, space: Space) -> CompileResult:
    return _compile_and_register(req.source, space)


@router.post("/run", response_model=RunResponse)
def run_program(req: RunRequest, space: Space) -> RunResponse:
    """Compile, then execute on the interpreter. A failed compile answers 422 COMPILE_FAILED.

    A runtime error or the step limit is not an HTTP error: it is the trace's outcome.
    """
    if req.executor != "interpreter":
        raise _not_ready("the gnucobol trace executor", "a GnuCOBOL trace emitter")
    if req.step_limit > MAX_RUN_STEPS:
        message = f"step_limit {req.step_limit} is above this server's maximum of {MAX_RUN_STEPS}"
        raise ApiException(422, "STEP_LIMIT_TOO_HIGH", message)
    result = _compile_and_register(req.source, space)
    if not result.ok or result.program is None:
        errors = sum(d.severity == "error" for d in result.diagnostics)
        message = f"{req.source.main} has {errors} compile error(s); fix them before running"
        raise ApiException(422, "COMPILE_FAILED", message, result.diagnostics)
    trace = interpret(result.program, stdin=req.stdin, step_limit=req.step_limit)
    trace_id = f"t-{uuid.uuid4().hex[:12]}"
    space.add_trace(trace_id, trace)
    return RunResponse(trace_id=trace_id, trace=trace, diagnostics=result.diagnostics)


@router.post("/layout", response_model=LayoutResponse)
def layout(req: LayoutRequest) -> LayoutResponse:
    records, diagnostics = record_layouts(req.source)
    if records is None:
        return LayoutResponse(diagnostics=diagnostics)
    wanted = req.record.upper()
    found = next((r for r in records if r.name.upper() == wanted), None)
    if found is None:
        diagnostics.append(
            Diagnostic(
                code=UNDEFINED_NAME,
                severity="error",
                message=f"record {req.record} is not an 01-level item in {req.source.main}",
                hint="known records: " + (", ".join(r.name for r in records) or "none"),
            )
        )
    return LayoutResponse(layout=found, diagnostics=diagnostics)


@router.post("/edgecase/run", response_model=EdgecaseRun)
def edgecase_run(req: EdgecaseRunRequest, space: Space, config: Config, client: Client) -> EdgecaseRun:
    """Run reference vs candidate on boundary cases (+ AI-proposed ones when asked).

    The verdict comes only from the deterministic comparator; AI cases are executed like any other.
    AI is optional: if it fails, the run goes ahead on boundary cases alone. The whole run must
    finish within RUN_BUDGET_S, or the request answers 504 EDGECASE_TIMEOUT.
    """
    reference, candidate = runnable(req.reference), runnable(req.candidate)
    ai_cases = _ai_cases(req, config, client) if req.include_ai_cases else []
    taken = {_key(c) for c in ai_cases}
    boundary = generate(req.mapping.input_layout, req.mapping, req.seed, req.max_cases)
    boundary = [c for c in boundary if _key(c) not in taken][: max(req.max_cases - len(ai_cases), 0)]
    try:
        result = run_edgecase(
            reference,
            candidate,
            req.mapping,
            seed=req.seed,
            cases=boundary + ai_cases,
            deadline=time.monotonic() + RUN_BUDGET_S,
        )
    except RunBudgetExceeded as exc:
        message = f"run exceeded {RUN_BUDGET_S}s ({exc}); lower max_cases"
        raise ApiException(504, "EDGECASE_TIMEOUT", message) from exc
    # Echo the specs as sent: the executed ones carry this host's interpreter path and repo root.
    result = result.model_copy(update={"reference": req.reference, "candidate": req.candidate})
    space.add_run(result, req.mapping)
    return result


def _key(case: TestCase) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((k, str(v)) for k, v in case.inputs.items()))


def _grounding_sources(req: EdgecaseRunRequest) -> dict[str, str]:
    """The COBOL side (program + copybooks) when there is one, else the reference script."""
    cobol = next((s.cobol for s in (req.reference, req.candidate) if s.cobol is not None), None)
    if cobol is None:
        paths = [req.reference.command[1]]
    else:
        books = [
            p.relative_to(REPO).as_posix()
            for d in cobol.copybook_dirs
            for p in sorted((REPO / d).glob("*"))
            if p.suffix.lower() in COPYBOOK_SUFFIXES and p.is_file()
        ]
        paths = [cobol.program, *books]
    return {p: (REPO / p).read_text(encoding="utf-8", errors="replace") for p in paths}


def _ai_cases(req: EdgecaseRunRequest, config: Config, client: Client) -> list[TestCase]:
    ctx = GroundingContext(sources=_grounding_sources(req), mapping=req.mapping)
    analyst = FailureAnalyst(client, config, ResponseCache(config.cache_dir))
    try:
        return analyst.propose_cases(ctx, max_cases=min(MAX_AI_CASES, req.max_cases)).cases
    except (
        MissingApiKeyError,
        CacheMissError,
        AiOutputError,
        AiUpstreamError,
        AiRateLimitedError,
        ToolError,
    ) as exc:
        log.warning("AI cases skipped, running boundary cases only: %s", type(exc).__name__)
        return []


class CaseTraceRequest(Strict):
    source: SourceBundle
    mapping: Mapping
    inputs: dict[str, str | None]
    step_limit: int = Field(default=100_000, ge=1, le=MAX_RUN_STEPS)


class CustomEdgecaseRequest(EdgecaseRunRequest):
    inputs: dict[str, str | None]


@router.post("/edgecase/case-trace", response_model=RunResponse)
def edgecase_case_trace(req: CaseTraceRequest, space: Space) -> RunResponse:
    """Pack one EDGECASE input into the COBOL fixed-width record and run the interpreter for its trace."""
    result = _compile_and_register(req.source, space)
    if not result.ok or result.program is None:
        errors = sum(d.severity == "error" for d in result.diagnostics)
        message = f"{req.source.main} has {errors} compile error(s); fix them before running"
        raise ApiException(422, "COMPILE_FAILED", message, result.diagnostics)
    try:
        record = _pack(req.mapping.input_layout, req.mapping, req.inputs).decode("latin-1")
    except Exception as exc:
        raise ApiException(422, "INVALID_CASE_INPUT", f"could not pack input record: {exc}") from exc
    trace = interpret(result.program, stdin=[record], step_limit=req.step_limit)
    trace_id = f"t-{uuid.uuid4().hex[:12]}"
    space.add_trace(trace_id, trace)
    return RunResponse(trace_id=trace_id, trace=trace, diagnostics=result.diagnostics)


@router.post("/edgecase/custom", response_model=EdgecaseRun)
def edgecase_custom(req: CustomEdgecaseRequest, space: Space) -> EdgecaseRun:
    """Run reference vs candidate on one user-supplied manual input case."""
    reference, candidate = runnable(req.reference), runnable(req.candidate)
    try:
        check_inputs(req.mapping, req.inputs)
    except ValueError as exc:
        raise ApiException(422, "INVALID_CASE_INPUT", str(exc)) from exc
    case = TestCase(
        id="manual-1",
        origin="manual",
        rule="manual",
        description="User-entered custom test case",
        inputs=req.inputs,
    )
    try:
        result = run_edgecase(
            reference,
            candidate,
            req.mapping,
            seed=req.seed,
            cases=[case],
            deadline=time.monotonic() + RUN_BUDGET_S,
        )
    except RunBudgetExceeded as exc:
        message = f"run exceeded {RUN_BUDGET_S}s ({exc})"
        raise ApiException(504, "EDGECASE_TIMEOUT", message) from exc
    result = result.model_copy(update={"reference": req.reference, "candidate": req.candidate})
    space.add_run(result, req.mapping)
    return result
