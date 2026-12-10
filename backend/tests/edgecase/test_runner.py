"""Differential runner (E-05)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cobolstudio.contracts.common import Pic
from cobolstudio.contracts.edgecase import AdapterSpec, CobolTarget, Execution, Mapping, TestCase
from cobolstudio.contracts.layout import LayoutField
from cobolstudio.edgecase.compare import _same, classify, judge
from cobolstudio.edgecase.generator import generate
from cobolstudio.edgecase.runner import run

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


def _docker_image() -> bool:
    if shutil.which("docker") is None:
        return False
    probe = ["docker", "image", "inspect", "cobolstudio/gnucobol:latest"]
    try:
        return subprocess.run(probe, capture_output=True, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False  # #93: a hung dockerd skips these tests instead of failing collection


def _loancalc_cobol() -> AdapterSpec:
    return AdapterSpec(
        name="LOANCALC (COBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl",
            input_record="LOAN-IN",
            output_record="LOAN-OUT",
        ),
        timeout_ms=20000,
    )


def test_generated_cases_find_three_classes_and_fixed_port_is_clean() -> None:
    mapping = _mapping()
    reference = _cmd("loancalc_fixed.py")
    buggy = run(reference, _cmd("loancalc.py"), mapping)
    assert {"ROUNDING", "TRUNCATION", "SIGN"} <= set(buggy.summary.by_class)
    assert all(item.detail for row in buggy.results for item in row.discrepancies)

    clean = run(reference, reference, mapping)
    assert clean.summary.mismatched == 0
    assert clean.summary.errored == 0


@pytest.mark.skipif(not _docker_image(), reason="needs docker and `make cobol-image`")
def test_loancalc_cobol_is_the_reference() -> None:
    mapping = _mapping()
    wanted = {"pos-max", "neg-min", "neg-max", "max+1"}
    cases = [
        case
        for case in generate(mapping.input_layout, mapping)
        if (case.target_field == "balance" and case.rule in wanted)
        or case.inputs in ({"balance": "9.00", "rate": "0.125", "days_late": "1"},)
    ]
    buggy = run(_loancalc_cobol(), _cmd("loancalc.py"), mapping, cases=cases)
    assert {"ROUNDING", "TRUNCATION", "SIGN"} <= set(buggy.summary.by_class)
    fixed = run(_loancalc_cobol(), _cmd("loancalc_fixed.py"), mapping, cases=cases)
    assert fixed.summary.matched == len(cases)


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
    assert classify("1.12", "1.125", field)[0] == "PRECISION"
    assert classify("0.00", "-0.01", field)[0] == "ROUNDING"
    assert classify("-1.13", "1.12", field)[0] == "SIGN"
    assert classify("1.13", "1.12", field)[0] == "ROUNDING"
    assert classify("49999.99", "11249999.99", field)[0] == "TRUNCATION"

    crashed = Execution(implementation="ref", status="crash", stderr="boom")
    other = Execution(implementation="cand", status="ok", outputs={"interest": "1.00"})
    case = TestCase(id="c", origin="manual", rule="zero", inputs={"balance": "0"})
    result, _seq = judge(case, crashed, other, _mapping(), 1)
    assert result.verdict == "error"
    assert result.discrepancies[0].klass == "CRASH"


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_non_finite_outputs_are_format_not_a_crash(bad: str) -> None:
    # Issue #36: these used to raise InvalidOperation / OverflowError.
    field = LayoutField(
        path="OUT.AMOUNT",
        name="AMOUNT",
        level=5,
        offset=0,
        length=4,
        usage="COMP-3",
        pic=Pic(raw="S9(5)V99", category="NUMERIC", digits=7, scale=2, signed=True),
    )
    assert classify("1.00", bad, field)[0] == "FORMAT"
    assert classify(bad, "1.00", field)[0] == "FORMAT"


def test_alphanumeric_outputs_compare_as_text() -> None:
    # Issue #35: "00123" vs "123" on a PIC X field used to count as a match.
    assert not _same("00123", "123", numeric=False)
    assert not _same("00000", "0", numeric=False)
    assert _same("1.50", "1.5", numeric=True)
    assert classify("00123", "123", None)[0] == "FORMAT"


def test_numeric_outputs_still_compare_by_value() -> None:
    mapping = _mapping()
    outputs = [m.json_path for m in mapping.fields if m.direction == "out"]
    reference = Execution(implementation="ref", status="ok", outputs=dict.fromkeys(outputs, "1.50"))
    candidate = Execution(implementation="cand", status="ok", outputs=dict.fromkeys(outputs, "1.5"))
    case = TestCase(id="c", origin="manual", rule="zero", inputs={"balance": "0"})
    result, _seq = judge(case, reference, candidate, mapping, 1)
    assert result.verdict == "match"
