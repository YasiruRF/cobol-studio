"""Code Analyst agent: explains paragraphs, fields, diagnostics and programs with cited claims."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel

from cobolstudio.contracts.ai import Claim, ExplainRequest, Explanation

from .cache import ResponseCache, make_key
from .config import AiConfig
from .llm import AiOutputError, ModelClient, generate_structured
from .prompting import (
    OUTPUT_RULES,
    ClaimDraft,
    digest,
    json_block,
    source_block,
    sources_digest,
    utc_now,
)
from .tools import GroundingContext, ToolError, bind_tools, get_dataflow, get_discrepancy, get_ir
from .verify import Verifier

AGENT = "code_analyst"

INSTRUCTION = (
    OUTPUT_RULES
    + """
Output JSON shape:
{"summary": "...", "claims": [{"text": "...", "kind": "fact|interpretation", "citations": [...]}],
 "suggested_fix": null}
For a compiler diagnostic, explain the cause in plain English and put the fix in "suggested_fix".
"""
)


class CacheMissError(AiOutputError):
    """Cache-only mode was requested and no recorded response exists."""


class ExplanationDraft(BaseModel):
    summary: str
    claims: list[ClaimDraft] = []
    suggested_fix: str | None = None


def _find_diagnostic(target_id: str, ctx: GroundingContext) -> dict[str, Any]:
    """target_id is `CODE` or `CODE:line`. Match the code exactly, and the line when given."""
    code, _, line = target_id.partition(":")
    if line and not line.isdigit():
        raise ToolError(f"bad diagnostic target (expected CODE or CODE:line): {target_id}")
    for d in ctx.diagnostics:
        if d.code == code and (not line or (d.src is not None and d.src.line == int(line))):
            return d.model_dump(mode="json")
    raise ToolError(f"diagnostic not found: {target_id}")


def target_facts(req: ExplainRequest, ctx: GroundingContext) -> dict[str, Any]:
    """Deterministic data about the target.

    Raises ToolError if the target does not exist, so no model call is spent on something that is not there.
    """
    if req.target_kind == "paragraph":
        return get_ir(ctx, req.target_id)
    if req.target_kind == "field":
        return get_dataflow(ctx, req.target_id)
    if req.target_kind == "discrepancy":
        return get_discrepancy(ctx, req.target_id)
    if req.target_kind == "diagnostic":
        return _find_diagnostic(req.target_id, ctx)
    if ctx.program is None:
        raise ToolError("no IR available")
    return {"program_id": ctx.program.program_id, "paragraphs": [p.name for p in ctx.program.paragraphs]}


def context_digest(ctx: GroundingContext) -> dict[str, str | None]:
    """Content of the trace and EDGECASE run the tools can read; no ids or timings."""
    found = [d.model_dump(mode="json", by_alias=True) for d in ctx.discrepancies()]
    return {
        "trace": digest(ctx.trace.model_dump(mode="json")) if ctx.trace is not None else None,
        "found": digest(found) if ctx.run is not None else None,
    }


class CodeAnalyst:
    agent: Literal["code_analyst", "failure_analyst"] = AGENT
    instruction: str = INSTRUCTION

    def __init__(
        self,
        client: ModelClient,
        config: AiConfig,
        cache: ResponseCache | None = None,
        now: Callable[[], str] = utc_now,
    ) -> None:
        self._client = client
        self._config = config
        self._cache = cache
        self._now = now

    def facts(self, req: ExplainRequest, ctx: GroundingContext) -> dict[str, Any]:
        return target_facts(req, ctx)

    def explain(self, req: ExplainRequest, ctx: GroundingContext) -> Explanation:
        facts = self.facts(req, ctx)  # raises ToolError for an unknown target, before any model call
        key = make_key(
            self.agent,
            {
                # trace_id / run_id are fresh per request (t-<uuid>, r-<seed>-<uuid>): key on what
                # they point to instead, so a recorded answer is reused for an identical re-run.
                "req": req.model_dump(mode="json", exclude={"trace_id", "run_id"}),
                "data": context_digest(ctx),
                "src": sources_digest(ctx),
                # Facts change when the target's data changes (e.g. d-0001 of a new EDGECASE run).
                "facts": digest(facts),
                "model": self._config.model,
            },
        )
        verifier = Verifier(ctx)
        if self._cache is not None:
            hit = self._cache.get_model(key, Explanation)
            if hit is not None:
                return verifier.explanation(hit)
        if self._config.use_cache_only:
            raise CacheMissError("no cached response and cache-only mode is on")

        prompt = "\n\n".join(
            [
                f"Explain this {req.target_kind}: {req.target_id}",
                f"Question: {req.question}" if req.question else "Give a short, accurate explanation.",
                json_block("Facts about the target", facts),
                "## Source\n" + source_block(ctx),
            ]
        )
        draft = generate_structured(
            self._client,
            ExplanationDraft,
            agent=self.agent,
            instruction=self.instruction,
            prompt=prompt,
            tools=bind_tools(ctx),
        )
        explanation = Explanation(
            target_kind=req.target_kind,
            target_id=req.target_id,
            summary=draft.summary,
            claims=[
                Claim(
                    text=c.text,
                    kind="fact" if c.kind == "fact" else "interpretation",
                    citations=c.citations,
                )
                for c in draft.claims
            ],
            agent=self.agent,
            model=self._config.model,
            generated_at=self._now(),
            suggested_fix=draft.suggested_fix,
        )
        explanation = verifier.explanation(explanation)
        if self._cache is not None:
            self._cache.put(key, explanation.model_dump(mode="json"))
        return explanation
