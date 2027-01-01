"""HTTP API request/response bodies (FastAPI, prefix /api).

POST /api/compile          CompileRequest   -> ir.CompileResult
POST /api/run              RunRequest       -> RunResponse
POST /api/layout           LayoutRequest    -> LayoutResponse
POST /api/edgecase/run        EdgecaseRunRequest     -> edgecase.EdgecaseRun
POST /api/edgecase/case-trace CaseTraceRequest       -> RunResponse
POST /api/edgecase/custom     CustomEdgecaseRequest  -> edgecase.EdgecaseRun
POST /api/ai/explain       ai.ExplainRequest -> ai.Explanation
POST /api/ai/rules         RulesRequest     -> ai.RuleCatalogue
GET  /api/health           -> Health
Errors: HTTP 4xx/5xx with ApiError body.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import Diagnostic, Strict
from .edgecase import AdapterSpec, Mapping
from .layout import RecordLayout
from .trace import Trace


class SourceBundle(Strict):
    files: dict[str, str] = Field(description="filename -> content (programs and copybooks)")
    main: str = Field(description="filename of the main program")


class CompileRequest(Strict):
    source: SourceBundle


class RunRequest(Strict):
    source: SourceBundle
    stdin: list[str] = []
    executor: Literal["interpreter", "gnucobol"] = "interpreter"
    step_limit: int = Field(default=100_000, ge=1, le=5_000_000)


class RunResponse(Strict):
    trace_id: str
    trace: Trace
    diagnostics: list[Diagnostic] = []


class LayoutRequest(Strict):
    source: SourceBundle
    record: str = Field(description="01-level name")


class LayoutResponse(Strict):
    layout: RecordLayout | None = None
    diagnostics: list[Diagnostic] = []


class EdgecaseRunRequest(Strict):
    reference: AdapterSpec
    candidate: AdapterSpec
    mapping: Mapping
    include_ai_cases: bool = False
    max_cases: int = Field(default=500, ge=1, le=10_000)
    seed: int = 0


class CaseTraceRequest(Strict):
    source: SourceBundle
    mapping: Mapping
    inputs: dict[str, str | None]
    step_limit: int = Field(default=100_000, ge=1, le=5_000_000)


class CustomEdgecaseRequest(EdgecaseRunRequest):
    inputs: dict[str, str | None]


class RulesRequest(Strict):
    program_id: str
    paragraphs: list[str] = Field(default=[], description="Empty = all paragraphs")


class ApiError(Strict):
    code: str
    message: str
    diagnostics: list[Diagnostic] = []


class Health(Strict):
    status: Literal["ok"] = "ok"
    version: str
    gnucobol: bool
    gemini: bool
