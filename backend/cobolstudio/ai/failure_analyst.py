"""Failure Analyst agent: explains EDGECASE discrepancies and proposes semantic edge cases.

The AI only EXPLAINS and PROPOSES inputs. Proposed cases are executed by the deterministic EDGECASE
runner, which alone decides match/mismatch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from cobolstudio.contracts.ai import ExplainRequest, Explanation
from cobolstudio.contracts.edgecase import TestCase

from .cache import make_key
from .code_analyst import CacheMissError, CodeAnalyst, target_facts
from .llm import generate_structured
from .prompting import OUTPUT_RULES, digest, json_block, source_block, sources_digest
from .tools import GroundingContext, ToolError, bind_tools

AGENT = "failure_analyst"
MAX_VALUE_CHARS = 64
MAX_TEXT_CHARS = 200

INSTRUCTION = (
    OUTPUT_RULES
    + """
You are the Failure Analyst. A modern port disagrees with the COBOL reference. Explain the ROOT CAUSE:
which COBOL rule (ROUNDED, truncation, COMP-3 sign, PIC scale...) the port gets wrong, citing the COBOL
source line and the discrepancy id. Put a concrete fix for the MODERN code in "suggested_fix"
(for Python: decimal.Decimal and an explicit rounding mode, never float).
Output JSON shape:
{"summary": "...", "claims": [{"text": "...", "kind": "fact|interpretation", "citations": [...]}],
 "suggested_fix": "..."}
"""
)

PROPOSE_INSTRUCTION = (
    OUTPUT_RULES
    + """
You are the Failure Analyst. Propose extra edge-case INPUTS that probe semantics the boundary generator
may miss (rounding ties, sign handling, scale loss, truncation near limits). Use only the input json_paths
from the mapping. Every value is a decimal or text STRING (never a JSON number), or null to omit.
Output JSON shape:
{"cases": [{"rule": "short-name", "description": "why", "target_field": "json_path",
            "inputs": {"json_path": "123.45"}}]}
"""
)


class CaseDraft(BaseModel):
    rule: str
    description: str = ""
    target_field: str | None = None
    inputs: dict[str, str | None]


class CasesDraft(BaseModel):
    cases: list[CaseDraft] = []


@dataclass
class ProposedCases:
    cases: list[TestCase]
    rejected: int = 0


class FailureAnalyst(CodeAnalyst):
    agent = AGENT
    instruction = INSTRUCTION

    def facts(self, req: ExplainRequest, ctx: GroundingContext) -> dict[str, Any]:
        facts = target_facts(req, ctx)
        if ctx.mapping is not None:
            facts["mapping_fields"] = [f.model_dump(mode="json") for f in ctx.mapping.fields]
        if ctx.run is not None:
            facts["lint"] = [f.model_dump(mode="json") for f in ctx.run.lint]
        return facts

    def explain_discrepancy(self, discrepancy_id: str, ctx: GroundingContext, program_id: str) -> Explanation:
        req = ExplainRequest(
            target_kind="discrepancy",
            target_id=discrepancy_id,
            program_id=program_id,
            run_id=ctx.run.run_id if ctx.run is not None else None,
        )
        return self.explain(req, ctx)

    def propose_cases(self, ctx: GroundingContext, max_cases: int = 10) -> ProposedCases:
        """Ask for semantic edge cases; keep only well-formed, new ones (ids `ai-1`, `ai-2`...)."""
        if ctx.mapping is None:
            raise ToolError("no mapping available")
        input_types = {f.json_path: f.json_type for f in ctx.mapping.fields if f.direction == "in"}
        existing = {tuple(sorted(c.inputs.items())) for c in (ctx.run.cases if ctx.run else [])}

        found = [d.model_dump(mode="json", by_alias=True) for d in ctx.discrepancies()]
        key = make_key(
            AGENT + ".cases",
            {
                "inputs": input_types,
                "found": digest(found),
                "src": sources_digest(ctx),
                "max": max_cases,
                "model": self._config.model,
            },
        )
        draft = self._cached_draft(key)
        if draft is None:
            if self._config.use_cache_only:
                raise CacheMissError("no cached response and cache-only mode is on")
            prompt = "\n\n".join(
                [
                    f"Propose up to {max_cases} edge cases.",
                    json_block("Input fields (json_path -> type)", input_types),
                    json_block("Discrepancies found so far", found),
                    "## Source\n" + source_block(ctx),
                ]
            )
            draft = generate_structured(
                self._client,
                CasesDraft,
                agent=AGENT,
                instruction=PROPOSE_INSTRUCTION,
                prompt=prompt,
                tools=bind_tools(ctx),
            )
            if self._cache is not None:
                self._cache.put(key, draft.model_dump(mode="json"))

        cases: list[TestCase] = []
        rejected = 0
        for c in draft.cases:
            inputs_key = tuple(sorted(c.inputs.items()))
            if (
                len(cases) >= max_cases
                or not _inputs_valid(c.inputs, input_types)
                or (c.target_field is not None and c.target_field not in input_types)
                or inputs_key in existing
                or len(c.rule) > MAX_TEXT_CHARS
                or len(c.description) > MAX_TEXT_CHARS
            ):
                rejected += 1
                continue
            existing.add(inputs_key)
            cases.append(
                TestCase(
                    id=f"ai-{len(cases) + 1}",
                    origin="ai_suggested",
                    rule=c.rule,
                    description=c.description,
                    target_field=c.target_field,
                    inputs=c.inputs,
                )
            )
        return ProposedCases(cases, rejected)

    def _cached_draft(self, key: str) -> CasesDraft | None:
        if self._cache is None:
            return None
        return self._cache.get_model(key, CasesDraft)


_DECIMAL = re.compile(r"-?[0-9]{1,30}(\.[0-9]{1,30})?")
_INTEGER = re.compile(r"-?[0-9]{1,30}")
_BOOLEAN = re.compile(r"true|false")


def _inputs_valid(inputs: dict[str, str | None], types: dict[str, str]) -> bool:
    """Known fields only; numbers must be plain decimal text (no exponent, spaces, underscores, NaN);
    booleans must be "true" or "false"."""
    if not inputs or any(k not in types for k in inputs):
        return False
    for k, v in inputs.items():
        if v is None:
            continue
        if len(v) > MAX_VALUE_CHARS:
            return False
        pattern = {"number": _DECIMAL, "integer": _INTEGER, "boolean": _BOOLEAN}.get(types[k])
        if pattern is not None and pattern.fullmatch(v) is None:
            return False
    return True
