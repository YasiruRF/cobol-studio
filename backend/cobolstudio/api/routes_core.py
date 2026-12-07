"""Compile / run / layout / EDGECASE routes.

/compile (C-06) and /layout (C-03) call into core and register compiled programs in the Workspace so
the AI routes can ground on them. /edgecase/run (E-05) runs only adapters that `guard.runnable`
allows and registers the run (add_run) so /api/ai/explain can explain its discrepancies.
/run (C-07) has not landed yet: it validates the request and answers 501 with an ApiError.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import APIRouter

from cobolstudio.ai.cache import ResponseCache
from cobolstudio.ai.code_analyst import CacheMissError
from cobolstudio.ai.config import MissingApiKeyError
from cobolstudio.ai.failure_analyst import FailureAnalyst
from cobolstudio.ai.llm import AiOutputError, AiUpstreamError
from cobolstudio.ai.tools import GroundingContext, ToolError
from cobolstudio.contracts.api import (
    CompileRequest,
    EdgecaseRunRequest,
    LayoutRequest,
    LayoutResponse,
    RunRequest,
    RunResponse,
)
from cobolstudio.contracts.common import Diagnostic
from cobolstudio.contracts.edgecase import AdapterSpec, EdgecaseRun, TestCase
from cobolstudio.contracts.ir import CompileResult
from cobolstudio.core.compiler import compile_bundle, record_layouts
from cobolstudio.edgecase.generator import generate
from cobolstudio.edgecase.runner import run as run_edgecase

from .errors import ApiException
from .guard import REPO, runnable
from .routes_ai import Client, Config, Space, _ai_error

router = APIRouter(prefix="/api")

UNDEFINED_NAME = "CS3010"
MAX_AI_CASES = 10


def _not_ready(what: str, task: str) -> ApiException:
    return ApiException(501, "NOT_IMPLEMENTED", f"{what} is not available yet ({task} has not landed)")


@router.post("/compile", response_model=CompileResult)
def compile_source(req: CompileRequest, space: Space) -> CompileResult:
    """Register every compile, failed ones too, so /api/ai/explain can explain error diagnostics.

    A failed compile has no IR and so no PROGRAM-ID: it is registered under the main file's stem
    (LOANCALC.cbl -> LOANCALC), which is the PROGRAM-ID by convention.
    """
    result = compile_bundle(req.source)
    stem = PurePosixPath(req.source.main).stem.upper()
    space.register_program(result.program, req.source.files, result.diagnostics, program_id=stem)
    return result


@router.post("/run", response_model=RunResponse)
def run_program(req: RunRequest) -> RunResponse:
    raise _not_ready("run", "C-07")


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
    """
    reference, candidate = runnable(req.reference), runnable(req.candidate)
    ai_cases = _ai_cases(req.reference, req, config, client) if req.include_ai_cases else []
    room = req.max_cases - len(ai_cases)
    boundary = generate(req.mapping.input_layout, req.mapping, req.seed, room) if room > 0 else []
    result = run_edgecase(reference, candidate, req.mapping, seed=req.seed, cases=boundary + ai_cases)
    # Echo the specs as sent: the executed ones carry this host's interpreter path and repo root.
    result = result.model_copy(update={"reference": req.reference, "candidate": req.candidate})
    space.add_run(result, req.mapping)
    return result


def _ai_cases(source: AdapterSpec, req: EdgecaseRunRequest, config: Config, client: Client) -> list[TestCase]:
    path = source.cobol.program if source.cobol is not None else source.command[1]
    ctx = GroundingContext(sources={path: (REPO / path).read_text(encoding="utf-8")}, mapping=req.mapping)
    analyst = FailureAnalyst(client, config, ResponseCache(config.cache_dir))
    try:
        return analyst.propose_cases(ctx, max_cases=min(MAX_AI_CASES, req.max_cases)).cases
    except (MissingApiKeyError, CacheMissError, AiOutputError, AiUpstreamError, ToolError) as exc:
        raise _ai_error(exc) from exc
