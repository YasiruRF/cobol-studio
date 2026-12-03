"""Citation verifier: deterministic check that every cited line/step/id really exists.

A claim is verified only if it has at least one citation and ALL its citations resolve.
Invalid or missing citations never drop a claim; they set verified=False so the UI shows "unverified".
"""

from __future__ import annotations

from cobolstudio.contracts.ai import BusinessRule, Citation, Claim, Explanation, RuleCatalogue

from .tools import GroundingContext


def _ir_ids(ctx: GroundingContext) -> set[str]:
    if ctx.program is None:
        return set()
    ids: set[str] = {f.id for f in ctx.program.fields} | {c.id for c in ctx.program.conditions}
    for p in ctx.program.paragraphs:
        ids.add(p.name)
        ids.update(b.id for b in p.blocks)
    return ids


class Verifier:
    def __init__(self, ctx: GroundingContext) -> None:
        self._ctx = ctx
        self._steps = {e.step for e in ctx.trace.events} if ctx.trace else set()
        self._discrepancies = {d.id for d in ctx.discrepancies()}
        self._ir_ids = _ir_ids(ctx)

    def citation_ok(self, c: Citation) -> bool:
        if c.kind == "source":
            return self._source_ok(c)
        if c.kind == "trace":
            return c.step is not None and c.step in self._steps
        if c.kind == "discrepancy":
            return c.ref is not None and c.ref in self._discrepancies
        return c.ref is not None and c.ref in self._ir_ids

    def _source_ok(self, c: Citation) -> bool:
        if c.src is None or c.src.file not in self._ctx.sources:
            return False
        total = len(self._ctx.sources[c.src.file].splitlines())
        end = c.src.end_line if c.src.end_line is not None else c.src.line
        return 1 <= c.src.line <= end <= total

    def claim(self, claim: Claim) -> Claim:
        ok = bool(claim.citations) and all(self.citation_ok(c) for c in claim.citations)
        return claim.model_copy(update={"verified": ok})

    def explanation(self, exp: Explanation) -> Explanation:
        return exp.model_copy(update={"claims": [self.claim(c) for c in exp.claims]})

    def rule_ok(self, rule: BusinessRule) -> bool:
        return bool(rule.citations) and all(self.citation_ok(c) for c in rule.citations)

    def catalogue(self, cat: RuleCatalogue) -> RuleCatalogue:
        """Return the catalogue with each rule's `verified` recomputed; the model cannot set it."""
        rules = [r.model_copy(update={"verified": self.rule_ok(r)}) for r in cat.rules]
        return cat.model_copy(update={"rules": rules})

    def catalogue_unverified(self, cat: RuleCatalogue) -> list[str]:
        """Ids of rules with at least one unresolvable citation."""
        return [r.id for r in cat.rules if not self.rule_ok(r)]
