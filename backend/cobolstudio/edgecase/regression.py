"""Save failing cases and replay them against one command.

A case is saved when it did not match (wrong value, candidate crash or
timeout) and the reference ran cleanly, so its outputs are the expectation.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from cobolstudio.contracts.edgecase import AdapterSpec, EdgecaseRun, Execution, Mapping, RegressionSuite

from .adapters import execute
from .compare import judge, summarize


def suite_from_run(name: str, mapping: Mapping, result: EdgecaseRun) -> RegressionSuite:
    by_id = {case.id: case for case in result.cases}
    cases = []
    expected: dict[str, dict[str, str | None]] = {}
    for row in result.results:
        if row.verdict == "match" or row.reference.status != "ok":
            continue
        case = by_id[row.case_id].model_copy(update={"origin": "regression"})
        cases.append(case)
        expected[case.id] = dict(row.reference.outputs or {})
    return RegressionSuite(name=name, mapping=mapping, cases=cases, expected=expected)


def save_suite(path: Path, suite: RegressionSuite) -> None:
    path.write_text(suite.model_dump_json(indent=2, by_alias=True), encoding="utf-8")


def load_suite(path: Path) -> RegressionSuite:
    return RegressionSuite.model_validate_json(path.read_text(encoding="utf-8"))


def replay(suite: RegressionSuite, candidate: AdapterSpec, *, run_id: str = "replay") -> EdgecaseRun:
    results = []
    seq = 1
    for case in suite.cases:
        actual = execute(candidate, suite.mapping, case.inputs)
        reference = Execution(
            implementation=suite.name,
            status="ok",
            outputs=dict(suite.expected.get(case.id, {})),
            stderr="",
            duration_ms=0,
        )
        result, seq = judge(case, reference, actual, suite.mapping, seq)
        results.append(result)
    return EdgecaseRun(
        run_id=run_id,
        created_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        reference=AdapterSpec(name=suite.name, kind="command", command=["regression-suite"]),
        candidate=candidate,
        cases=list(suite.cases),
        results=results,
        summary=summarize(results),
    )
