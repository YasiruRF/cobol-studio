"""Static mapping lint (E-02)."""

from pathlib import Path

from cobolstudio.contracts.common import Pic
from cobolstudio.contracts.edgecase import FieldMapping, Mapping
from cobolstudio.contracts.layout import LayoutField, RecordLayout
from cobolstudio.edgecase.lint import lint

ROOT = Path(__file__).resolve().parents[3]


def _mapping() -> Mapping:
    path = ROOT / "samples" / "loancalc" / "mapping.json"
    return Mapping.model_validate_json(path.read_text(encoding="utf-8"))


def test_loancalc_flags_comp3_to_float() -> None:
    mapping = _mapping()
    found = lint(mapping.input_layout, mapping)
    hits = [item for item in found if item.rule == "COMP3_TO_FLOAT"]
    assert hits
    assert all(item.severity == "high" for item in hits)
    assert any(item.json_path == "balance" for item in hits)


def test_other_risky_mappings() -> None:
    pic_int = Pic(raw="S9(7)V99", category="NUMERIC", digits=9, scale=2, signed=True)
    pic_x = Pic(raw="X(8)", category="ALPHANUMERIC", digits=8, scale=0, signed=False)
    layout = RecordLayout(
        name="REC",
        length=13,
        fields=[
            LayoutField(
                path="REC.AMOUNT",
                name="AMOUNT",
                level=5,
                offset=0,
                length=5,
                usage="COMP-3",
                pic=pic_int,
            ),
            LayoutField(
                path="REC.NAME",
                name="NAME",
                level=5,
                offset=5,
                length=8,
                usage="DISPLAY",
                pic=pic_x,
            ),
        ],
    )
    mapping = Mapping(
        input_layout=layout,
        output_layout=layout,
        fields=[
            FieldMapping(cobol_path="REC.AMOUNT", json_path="amount", direction="in", json_type="integer"),
            FieldMapping(cobol_path="REC.NAME", json_path="name", direction="in", json_type="number"),
        ],
    )
    rules = {item.rule for item in lint(layout, mapping)}
    assert {"SCALE_TO_INT", "SIGN_DROPPED", "LENGTH_MISMATCH"} <= rules
