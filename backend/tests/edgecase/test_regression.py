"""Regression suite save and replay (E-06)."""

import sys
from pathlib import Path

from cobolstudio.contracts.edgecase import AdapterSpec, Mapping
from cobolstudio.edgecase.generator import generate
from cobolstudio.edgecase.regression import load_suite, replay, save_suite, suite_from_run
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


def test_saved_suite_fails_on_buggy_port_and_passes_on_fixed(tmp_path: Path) -> None:
    mapping = _mapping()
    fixed = _cmd("loancalc_fixed.py")
    buggy = _cmd("loancalc.py")
    found = run(fixed, buggy, mapping)
    suite = suite_from_run("loancalc", mapping, found)
    path = tmp_path / "loancalc.suite.json"
    save_suite(path, suite)
    loaded = load_suite(path)

    again = replay(loaded, buggy)
    assert again.summary.mismatched > 0

    clean = replay(loaded, fixed)
    assert clean.summary.mismatched == 0
    assert clean.summary.errored == 0


def test_crashing_candidate_cases_are_saved() -> None:
    mapping = _mapping()
    fixed = _cmd("loancalc_fixed.py")
    crasher = AdapterSpec(name="crash", kind="command", command=[sys.executable, "-c", "raise SystemExit(3)"])
    found = run(fixed, crasher, mapping, cases=generate(mapping.input_layout, mapping, max_cases=2))
    suite = suite_from_run("loancalc", mapping, found)
    assert len(suite.cases) == 2
    assert replay(suite, crasher).summary.errored == 2
    assert replay(suite, fixed).summary.matched == 2
