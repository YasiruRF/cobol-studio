"""Business-rule catalogue agent: proposes plain-English rules per paragraph, each with citations."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from pydantic import BaseModel

from cobolstudio.contracts.ai import BusinessRule, Citation, RuleCatalogue

from .cache import ResponseCache, make_key
from .code_analyst import CacheMissError
from .config import AiConfig
from .llm import ModelClient, generate_structured
from .prompting import OUTPUT_RULES, json_block, source_block, sources_digest
from .tools import GroundingContext, ToolError, bind_tools, get_ir
from .verify import Verifier

log = logging.getLogger(__name__)

AGENT = "code_analyst"

INSTRUCTION = (
    OUTPUT_RULES
    + """
Propose business rules implemented by ONE paragraph. A rule is one plain-English statement such as
"Late fee is 2% when overdue > 30 days". Every rule needs at least one citation.
Output JSON shape: {"rules": [{"statement": "...", "citations": [...]}]}
"""
)


class RuleDraft(BaseModel):
    statement: str
    citations: list[Citation] = []


class RulesDraft(BaseModel):
    rules: list[RuleDraft] = []


@dataclass
class RulesOutcome:
    catalogue: RuleCatalogue
    unverified_ids: list[str] = field(default_factory=list)
    dropped_uncited: int = 0


class RuleCataloguer:
    def __init__(self, client: ModelClient, config: AiConfig, cache: ResponseCache | None = None) -> None:
        self._client = client
        self._config = config
        self._cache = cache

    def propose(self, paragraphs: list[str], ctx: GroundingContext) -> RulesOutcome:
        """Propose rules for the given paragraphs (empty list = all). Rule ids are deterministic."""
        if ctx.program is None:
            raise ToolError("no IR available")
        program_id = ctx.program.program_id
        names = list(dict.fromkeys(paragraphs)) or [p.name for p in ctx.program.paragraphs]
        rules: list[BusinessRule] = []
        dropped = 0
        for name in names:
            draft = self._draft(name, ctx)
            n = 0
            for r in draft.rules:
                if not r.citations:
                    dropped += 1
                    continue
                n += 1
                rules.append(
                    BusinessRule(
                        id=f"rule-{name}-{n}",
                        program_id=program_id,
                        paragraph=name,
                        statement=r.statement,
                        citations=r.citations,
                    )
                )
        verifier = Verifier(ctx)
        catalogue = verifier.catalogue(RuleCatalogue(program_id=program_id, rules=rules))
        if dropped:
            # BusinessRule requires >= 1 citation, so an uncited rule cannot be represented.
            log.warning("dropped %d uncited rule(s) from the model reply", dropped)
        return RulesOutcome(catalogue, verifier.catalogue_unverified(catalogue), dropped)

    def _draft(self, paragraph: str, ctx: GroundingContext) -> RulesDraft:
        key = make_key(
            AGENT + ".rules",
            {"para": paragraph, "src": sources_digest(ctx), "model": self._config.model},
        )
        if self._cache is not None:
            hit = self._cache.get_model(key, RulesDraft)
            if hit is not None:
                return hit
        if self._config.use_cache_only:
            raise CacheMissError("no cached response and cache-only mode is on")
        prompt = "\n\n".join(
            [
                f"Propose business rules for paragraph: {paragraph}",
                json_block("IR of the paragraph", get_ir(ctx, paragraph)),
                "## Source\n" + source_block(ctx),
            ]
        )
        draft = generate_structured(
            self._client,
            RulesDraft,
            agent=AGENT,
            instruction=INSTRUCTION,
            prompt=prompt,
            tools=bind_tools(ctx),
        )
        if self._cache is not None:
            self._cache.put(key, draft.model_dump(mode="json"))
        return draft
