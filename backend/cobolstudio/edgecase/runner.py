"""Run reference and candidate adapters and collect an EdgecaseRun."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from uuid import uuid4

from cobolstudio.contracts.edgecase import AdapterSpec, EdgecaseRun, Mapping, TestCase

from .adapters import execute
from .compare import judge, summarize
from .generator import generate
from .lint import lint


class RunBudgetExceeded(Exception):
    """The run passed its deadline (time.monotonic()) before every case finished."""


def run(
    reference: AdapterSpec,
    candidate: AdapterSpec,
    mapping: Mapping,
    *,
    seed: int = 0,
    max_cases: int = 500,
    cases: list[TestCase] | None = None,
    run_id: str | None = None,
    deadline: float | None = None,
) -> EdgecaseRun:
    chosen = list(cases) if cases is not None else generate(mapping.input_layout, mapping, seed, max_cases)
    results = []
    seq = 1
    for case in chosen:
        if deadline is not None and time.monotonic() > deadline:
            raise RunBudgetExceeded(f"stopped after {len(results)} of {len(chosen)} cases")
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
