"""Differential runner (E-05)."""

import sys
from pathlib import Path

from cobolstudio.contracts.common import Pic
from cobolstudio.contracts.edgecase import AdapterSpec, Execution, Mapping, TestCase
from cobolstudio.contracts.layout import LayoutField
from cobolstudio.edgecase.compare import classify, judge
from cobolstudio.edgecase.runner import demo_probe_cases, run

ROOT = Path(__file__).resolve().parents[3]


def _mapping() -> Mapping:
    path = ROOT / "samples" / "loancalc" / "mapping.json"
    return Mapping.model_validate_json(path.read_text(encoding="utf-8"))


def _cmd(script: str) -> AdapterSpec:
    return AdapterSpec(
        name=script,
        kind="command",
        command=[sys.executable, str(ROOT / "samples" / "loancalc" / script)],
        timeout_ms=10000,
    )


def test_buggy_port_finds_three_classes_and_fixed_port_is_clean() -> None:
    mapping = _mapping()
    reference = _cmd("loancalc_fixed.py")
    buggy = run(reference, _cmd("loancalc.py"), mapping, cases=demo_probe_cases())
    assert {"ROUNDING", "TRUNCATION", "SIGN"} <= set(buggy.summary.by_class)
    assert all(item.detail for row in buggy.results for item in row.discrepancies)

    clean = run(reference, reference, mapping, cases=demo_probe_cases())
    assert clean.summary.mismatched == 0
    assert clean.summary.errored == 0
    assert sum(len(row.discrepancies) for row in clean.results) == 0


def test_classify_overflow_precision_and_format() -> None:
    field = LayoutField(
        path="OUT.AMOUNT",
        name="AMOUNT",
        level=5,
        offset=0,
        length=4,
        usage="COMP-3",
        pic=Pic(raw="S9(5)V99", category="NUMERIC", digits=7, scale=2, signed=True),
    )
    assert classify("5.00", "1000000.00", field)[0] == "OVERFLOW"
    assert classify("1.125", "1.13", field)[0] == "PRECISION"
    assert classify("abc", "1.00", field)[0] == "FORMAT"

    crashed = Execution(implementation="ref", status="crash", stderr="boom")
    other = Execution(implementation="cand", status="ok", outputs={"interest": "1.00"})
    case = TestCase(id="c", origin="manual", rule="zero", inputs={"balance": "0"})
    result, _seq = judge(case, crashed, other, _mapping(), 1)
    assert result.verdict == "error"
    assert result.discrepancies[0].klass == "CRASH"
