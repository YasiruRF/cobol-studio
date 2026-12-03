"""Compile / run / layout / EDGECASE routes.

These call into core/ and edgecase/, which other members own and have not landed yet (C-06, C-07, E-05).
Until then each route validates its request and answers 501 with an ApiError. When the owner module
lands, replace the body of the matching function with the call and register results in the Workspace
(register_program / add_trace / add_run) so the AI routes can ground on them.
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
)
from cobolstudio.contracts.edgecase import EdgecaseRun
from cobolstudio.contracts.ir import CompileResult

from .errors import ApiException

router = APIRouter(prefix="/api")


def _not_ready(what: str, task: str) -> ApiException:
    return ApiException(501, "NOT_IMPLEMENTED", f"{what} is not available yet ({task} has not landed)")


@router.post("/compile", response_model=CompileResult)
def compile_source(req: CompileRequest) -> CompileResult:
    raise _not_ready("compile", "C-06")


@router.post("/run", response_model=RunResponse)
def run_program(req: RunRequest) -> RunResponse:
    raise _not_ready("run", "C-07")


@router.post("/layout", response_model=LayoutResponse)
def layout(req: LayoutRequest) -> LayoutResponse:
    raise _not_ready("layout", "C-03")


@router.post("/edgecase/run", response_model=EdgecaseRun)
def edgecase_run(req: EdgecaseRunRequest) -> EdgecaseRun:
    raise _not_ready("edgecase run", "E-05")
