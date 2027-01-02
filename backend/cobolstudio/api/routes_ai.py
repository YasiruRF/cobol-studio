"""AI routes: thin wrappers over cobolstudio.ai. The model never decides pass/fail."""

from __future__ import annotations

import threading
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from cobolstudio.ai.cache import ResponseCache
from cobolstudio.ai.code_analyst import CacheMissError, CodeAnalyst
from cobolstudio.ai.config import AiConfig, MissingApiKeyError, load_config
from cobolstudio.ai.failure_analyst import FailureAnalyst
from cobolstudio.ai.llm import AdkModelClient, AiOutputError, AiUpstreamError, ModelClient
from cobolstudio.ai.ratelimit import AiRateLimitedError, RateLimitedClient, RateLimiter
from cobolstudio.ai.rules import RuleCataloguer
from cobolstudio.ai.tools import GroundingContext, ToolError
from cobolstudio.contracts.ai import ExplainRequest, Explanation, RuleCatalogue
from cobolstudio.contracts.api import RulesRequest

from .errors import ApiException
from .state import MissingContextError, Workspace

router = APIRouter(prefix="/api/ai")


def get_config() -> AiConfig:
    return load_config()


_limiters: dict[tuple[int, int], RateLimiter] = {}
_limiters_lock = threading.Lock()


def shared_limiter(config: AiConfig) -> RateLimiter:
    """One limiter per process (per limit setting), shared by every request."""
    key = (config.requests_per_minute, config.max_concurrency)
    with _limiters_lock:
        if key not in _limiters:
            _limiters[key] = RateLimiter(config.requests_per_minute, config.max_concurrency)
        return _limiters[key]


def get_model_client(config: Annotated[AiConfig, Depends(get_config)]) -> ModelClient:
    return RateLimitedClient(AdkModelClient(config), shared_limiter(config))


def get_workspace(
    request: Request, x_studio_session: Annotated[str, Header(max_length=64)] = ""
) -> Workspace:
    """The caller's own view of the workspace. Callers that send no session id share one."""
    return request.app.state.workspace.scoped(x_studio_session)


Config = Annotated[AiConfig, Depends(get_config)]
Client = Annotated[ModelClient, Depends(get_model_client)]
Space = Annotated[Workspace, Depends(get_workspace)]


def _context(space: Workspace, program_id: str, trace_id: str | None, run_id: str | None) -> GroundingContext:
    try:
        return space.context(program_id, trace_id, run_id)
    except MissingContextError as exc:
        raise ApiException(404, "CONTEXT_NOT_FOUND", str(exc)) from exc


def _ai_error(exc: Exception) -> ApiException:
    if isinstance(exc, MissingApiKeyError):
        return ApiException(
            503, "AI_UNAVAILABLE", "Gemini is not configured (GEMINI_API_KEY) and no cached answer exists"
        )
    if isinstance(exc, CacheMissError):
        return ApiException(503, "AI_CACHE_MISS", "no cached AI response for this request")
    if isinstance(exc, AiRateLimitedError):
        return ApiException(429, "AI_RATE_LIMITED", "too many AI requests; wait a moment and try again")
    if isinstance(exc, AiOutputError):
        return ApiException(502, "AI_BAD_OUTPUT", "the AI returned invalid output; try again")
    if isinstance(exc, AiUpstreamError):
        return ApiException(502, "AI_UPSTREAM_ERROR", "the AI service is unavailable; try again")
    if isinstance(exc, ToolError):
        return ApiException(404, "CONTEXT_NOT_FOUND", str(exc))
    raise exc


@router.post("/explain", response_model=Explanation)
def explain(req: ExplainRequest, config: Config, client: Client, space: Space) -> Explanation:
    ctx = _context(space, req.program_id, req.trace_id, req.run_id)
    cache = ResponseCache(config.cache_dir)
    agent_cls = FailureAnalyst if req.target_kind == "discrepancy" else CodeAnalyst
    try:
        return agent_cls(client, config, cache).explain(req, ctx)
    except (MissingApiKeyError, AiOutputError, AiUpstreamError, AiRateLimitedError, ToolError) as exc:
        raise _ai_error(exc) from exc


@router.post("/rules", response_model=RuleCatalogue)
def rules(req: RulesRequest, config: Config, client: Client, space: Space) -> RuleCatalogue:
    ctx = _context(space, req.program_id, None, None)
    known = {p.name for p in ctx.program.paragraphs} if ctx.program else set()
    unknown = [p for p in req.paragraphs if p not in known]
    if unknown:
        raise ApiException(404, "CONTEXT_NOT_FOUND", f"unknown paragraph: {unknown[0]}")
    cache = ResponseCache(config.cache_dir)
    try:
        return RuleCataloguer(client, config, cache).propose(req.paragraphs, ctx).catalogue
    except (MissingApiKeyError, AiOutputError, AiUpstreamError, AiRateLimitedError, ToolError) as exc:
        raise _ai_error(exc) from exc
