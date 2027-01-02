"""Day-1 contracts. Source of truth for contracts/schema and web/src/types/contracts.ts.

CHANGING ANYTHING HERE IS A CONTRACT CHANGE: label the PR `contract-change`,
regenerate (`make contracts`), and get Lead approval. See docs/contracts.md.
"""

from . import ai, api, common, edgecase, ir, layout, trace
from .common import CONTRACTS_VERSION

ROOT_MODELS = [
    ir.Program,
    ir.CompileResult,
    layout.RecordLayout,
    trace.Trace,
    edgecase.AdapterSpec,
    edgecase.Mapping,
    edgecase.LintFinding,
    edgecase.EdgecaseRun,
    edgecase.RegressionSuite,
    ai.ExplainRequest,
    ai.Explanation,
    ai.RuleCatalogue,
    api.CompileRequest,
    api.RunRequest,
    api.RunResponse,
    api.LayoutRequest,
    api.LayoutResponse,
    api.EdgecaseRunRequest,
    api.CaseTraceRequest,
    api.CustomEdgecaseRequest,
    api.RulesRequest,
    api.ApiError,
    api.Health,
]

__all__ = ["CONTRACTS_VERSION", "ROOT_MODELS", "ai", "api", "common", "edgecase", "ir", "layout", "trace"]
