"""Compile / run / layout / EDGECASE routes.

/compile (C-06) and /layout (C-03) call into core and register compiled programs in the Workspace so
the AI routes can ground on them. /run (C-07) and /edgecase/run (E-05) depend on modules that have not
landed yet: they validate the request and answer 501 with an ApiError. When the owner module lands,
replace the body of the matching function with the call and register results in the Workspace
(add_trace / add_run).
"""

from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import APIRouter

from cobolstudio.contracts.api import (
    CompileRequest,
    EdgecaseRunRequest,
    LayoutRequest,
    LayoutResponse,
    RunRequest,
    RunResponse,
)
from cobolstudio.contracts.common import Diagnostic
from cobolstudio.contracts.edgecase import EdgecaseRun
from cobolstudio.contracts.ir import CompileResult
from cobolstudio.core.compiler import compile_bundle, record_layouts

from .errors import ApiException
from .routes_ai import Space

router = APIRouter(prefix="/api")

UNDEFINED_NAME = "CS3010"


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
def edgecase_run(req: EdgecaseRunRequest) -> EdgecaseRun:
    raise _not_ready("edgecase run", "E-05")
