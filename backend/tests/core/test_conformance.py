"""Conformance suite (C-08): compare the IR interpreter against GnuCOBOL golden outputs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.interpreter import run as interpret

CONF_DIR = Path(__file__).resolve().parents[3] / "samples" / "conformance"
EXPECTED: dict[str, str] = json.loads((CONF_DIR / "expected.json").read_text(encoding="utf-8"))
PROGRAMS = sorted(p.name for p in CONF_DIR.glob("*.cbl"))


def test_conformance_has_at_least_15_programs() -> None:
    assert len(PROGRAMS) >= 15
    assert set(PROGRAMS) == set(EXPECTED)


@pytest.mark.parametrize("name", PROGRAMS)
def test_conformance_matches_gnucobol(name: str) -> None:
    source = (CONF_DIR / name).read_text(encoding="utf-8")
    result = compile_bundle(SourceBundle(main=name, files={name: source}))
    assert result.ok and result.program is not None, [d.model_dump() for d in result.diagnostics]
    trace = interpret(result.program)
    assert trace.outcome.status == "completed", trace.outcome
    assert trace.outcome.stdout == EXPECTED[name]
