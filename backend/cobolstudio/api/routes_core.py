"""Compile / run / layout / EDGECASE routes.

/compile (C-06) and /layout (C-03) call into core and register compiled programs in the Workspace so
the AI routes can ground on them. /run (C-07) and /edgecase/run (E-05) depend on modules that have not
landed yet: they validate the request and answer 501 with an ApiError. When the owner module lands,
replace the body of the matching function with the call and register results in the Workspace
(add_trace / add_run).
"""

from __future__ import annotations

from fastapi import APIRouter

from cobolstudio.contracts.api import (
    CompileRequest,
    EdgecaseRunRequest,
    LayoutRequest,
    LayoutResponse,
    RunRequest,
    RunResponse,
    SourceBundle,
)
from cobolstudio.contracts.common import Diagnostic
from cobolstudio.contracts.edgecase import EdgecaseRun
from cobolstudio.contracts.ir import CompileResult
from cobolstudio.contracts.layout import RecordLayout
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.lexer import tokenize
from cobolstudio.core.parser import parse
from cobolstudio.core.preprocess import preprocess
from cobolstudio.core.semantic import analyze

from .errors import ApiException
from .routes_ai import Space

router = APIRouter(prefix="/api")

UNDEFINED_NAME = "CS3010"


def _not_ready(what: str, task: str) -> ApiException:
    return ApiException(501, "NOT_IMPLEMENTED", f"{what} is not available yet ({task} has not landed)")


@router.post("/compile", response_model=CompileResult)
def compile_source(req: CompileRequest, space: Space) -> CompileResult:
    result = compile_bundle(req.source)
    if result.ok and result.program is not None:
        space.register_program(result.program, req.source.files, result.diagnostics)
    return result


@router.post("/run", response_model=RunResponse)
def run_program(req: RunRequest) -> RunResponse:
    raise _not_ready("run", "C-07")


@router.post("/layout", response_model=LayoutResponse)
def layout(req: LayoutRequest) -> LayoutResponse:
    records, diagnostics = _record_layouts(req.source)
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
def edgecase_run(req: EdgecaseRunRequest) -> EdgecaseRun:
    raise _not_ready("edgecase run", "E-05")


def _record_layouts(bundle: SourceBundle) -> tuple[list[RecordLayout] | None, list[Diagnostic]]:
    """Run the compiler front end up to the Data Division layout.

    Returns (None, diagnostics) when the source does not parse or the layout itself has errors.
    Procedure Division errors do not block the layout, but their diagnostics are returned.
    """
    pre = preprocess(bundle)
    lexed = tokenize(pre.lines)
    parsed = parse(lexed.tokens)
    diagnostics = [*pre.diagnostics, *lexed.diagnostics, *parsed.diagnostics]
    if parsed.program is None or any(d.severity == "error" for d in diagnostics):
        return None, diagnostics
    checked = analyze(parsed.program)
    diagnostics += checked.diagnostics
    if not checked.layout.ok:
        return None, diagnostics
    return checked.layout.records, diagnostics
