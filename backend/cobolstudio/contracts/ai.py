"""AI layer contracts. Principle: AI EXPLAINS, it never decides pass/fail.

Every claim is labelled fact|interpretation and must carry citations.
A claim whose citations fail verification is returned with verified=False
and the UI shows it as "unverified".
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import SrcLoc, Strict


class Citation(Strict):
    kind: Literal["source", "trace", "discrepancy", "ir"]
    src: SrcLoc | None = Field(default=None, description="kind=source")
    step: int | None = Field(default=None, description="kind=trace: TraceEvent.step")
    ref: str | None = Field(default=None, description="kind=discrepancy|ir: id")


class Claim(Strict):
    text: str
    kind: Literal["fact", "interpretation"]
    citations: list[Citation] = []
    verified: bool = False


ExplainTargetKind = Literal["paragraph", "field", "diagnostic", "discrepancy", "program"]


class ExplainRequest(Strict):
    target_kind: ExplainTargetKind
    target_id: str = Field(description="Paragraph name, DataItem id, Diagnostic code+line, Discrepancy id")
    question: str | None = None
    program_id: str
    trace_id: str | None = None
    run_id: str | None = None


class Explanation(Strict):
    target_kind: ExplainTargetKind
    target_id: str
    summary: str
    claims: list[Claim]
    agent: Literal["code_analyst", "failure_analyst"]
    model: str
    generated_at: str = Field(description="ISO-8601 UTC")
    suggested_fix: str | None = None


RuleStatus = Literal["proposed", "accepted", "edited", "rejected"]


class BusinessRule(Strict):
    id: str
    program_id: str
    paragraph: str
    statement: str = Field(description="Plain-English rule, e.g. 'Late fee is 2% when overdue > 30 days'")
    citations: list[Citation] = Field(min_length=1)
    status: RuleStatus = "proposed"
    reviewer: str | None = None
    reviewer_note: str | None = None
    verified: bool = Field(
        default=False,
        description="True only if every citation resolves (set by the verifier, never by the model)",
    )


class RuleCatalogue(Strict):
    program_id: str
    rules: list[BusinessRule] = []
