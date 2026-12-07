"""Run reference and candidate adapters and collect an EdgecaseRun."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from cobolstudio.contracts.edgecase import AdapterSpec, EdgecaseRun, Mapping, TestCase

from .adapters import execute
from .compare import judge, summarize
from .generator import generate
from .lint import lint


def demo_probe_cases() -> list[TestCase]:
    """Three LOANCALC inputs that separate rounding, truncation and sign."""
    rows = (
        ("probe-round", "round-half", "9.00", "9.00 * 0.125 lands on 1.125"),
        ("probe-trunc", "max+1", "99999.99", "sum does not fit PIC S9(5)V99"),
        ("probe-sign", "neg-min", "-9.00", "negative balance"),
    )
    cases: list[TestCase] = []
    for case_id, rule, balance, description in rows:
        cases.append(
            TestCase(
                id=case_id,
                origin="manual",
                rule=rule,
                description=description,
                target_field="balance",
                inputs={"balance": balance, "rate": "0.125", "days_late": "0"},
            )
        )
    return cases


def run(
    reference: AdapterSpec,
    candidate: AdapterSpec,
    mapping: Mapping,
    *,
    seed: int = 0,
    max_cases: int = 500,
    cases: list[TestCase] | None = None,
    run_id: str | None = None,
) -> EdgecaseRun:
    chosen = list(cases) if cases is not None else generate(mapping.input_layout, mapping, seed, max_cases)
    results = []
    seq = 1
    for case in chosen:
        ref = execute(reference, mapping, case.inputs)
        cand = execute(candidate, mapping, case.inputs)
        result, seq = judge(case, ref, cand, mapping, seq)
        results.append(result)
    return EdgecaseRun(
        run_id=run_id or f"r-{seed}-{uuid4().hex[:8]}",
        created_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        reference=reference,
        candidate=candidate,
        lint=lint(mapping.input_layout, mapping),
        cases=chosen,
        results=results,
        summary=summarize(results),
    )
