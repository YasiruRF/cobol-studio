"""Contract guard-rails. If these fail, a contract or an example drifted."""

import json
import pathlib

import pytest

from cobolstudio.contracts import ai, edgecase, ir, layout, trace
from cobolstudio.contracts.schema import build_schema

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "contracts" / "examples"
SCHEMA = ROOT / "contracts" / "schema" / "cobolstudio.schema.json"

EXAMPLE_MODELS = {
    "ir.program": ir.Program,
    "layout.record": layout.RecordLayout,
    "trace.run": trace.Trace,
    "edgecase.run": edgecase.EdgecaseRun,
    "ai.explanation": ai.Explanation,
}


@pytest.mark.parametrize("name", sorted(EXAMPLE_MODELS))
def test_example_validates_and_roundtrips(name):
    raw = json.loads((EXAMPLES / f"{name}.json").read_text())
    model = EXAMPLE_MODELS[name].model_validate(raw)
    again = json.loads(model.model_dump_json(by_alias=True, exclude_none=True))
    assert again == raw


def test_every_example_file_is_registered():
    files = {p.stem for p in EXAMPLES.glob("*.json")}
    assert files == set(EXAMPLE_MODELS)


def test_schema_file_is_up_to_date():
    assert json.loads(SCHEMA.read_text()) == build_schema(), "Run `make contracts` and commit the result."


def test_unknown_fields_are_rejected():
    with pytest.raises(ValueError):
        layout.RecordLayout.model_validate({"name": "X", "length": 1, "fields": [], "surprise": True})


def test_program_block_ids_are_consistent():
    prog = ir.Program.model_validate(json.loads((EXAMPLES / "ir.program.json").read_text()))
    ids = {b.id for p in prog.paragraphs for b in p.blocks}
    paras = {p.name for p in prog.paragraphs}
    for p in prog.paragraphs:
        assert p.entry_block in ids
        for b in p.blocks:
            t = b.terminator
            targets = {
                "JUMP": [getattr(t, "target", None)],
                "BRANCH": [getattr(t, "if_true", None), getattr(t, "if_false", None)],
            }.get(t.op, [])
            assert all(x in ids for x in targets)
            for i in b.instrs:
                if i.op == "PERFORM_CALL":
                    assert i.para in paras
