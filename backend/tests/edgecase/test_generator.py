"""Boundary case generator (E-03)."""

from decimal import Decimal
from pathlib import Path

from cobolstudio.contracts.edgecase import Mapping
from cobolstudio.edgecase.generator import generate

ROOT = Path(__file__).resolve().parents[3]


def _mapping() -> Mapping:
    path = ROOT / "samples" / "loancalc" / "mapping.json"
    return Mapping.model_validate_json(path.read_text(encoding="utf-8"))


def test_same_seed_is_identical_and_covers_loan_picture() -> None:
    mapping = _mapping()
    first = generate(mapping.input_layout, mapping, seed=1, max_cases=500)
    second = generate(mapping.input_layout, mapping, seed=1, max_cases=500)
    assert first == second

    by_rule = {(case.rule, case.target_field): case for case in first}
    assert by_rule[("round-half", "balance")].inputs["balance"] == "0.005"
    assert Decimal(by_rule[("max+1", "balance")].inputs["balance"]) > Decimal("9999999.99")

    shifted = generate(mapping.input_layout, mapping, seed=2, max_cases=500)
    assert shifted[0].id != first[0].id
    assert [case.inputs for case in shifted] == [case.inputs for case in first]
    assert len(generate(mapping.input_layout, mapping, seed=1, max_cases=3)) == 3


def test_pairs_cover_half_unit_products() -> None:
    mapping = _mapping()
    cases = generate(mapping.input_layout, mapping)
    inputs = [case.inputs for case in cases]
    assert {"balance": "9.00", "rate": "0.125", "days_late": "1"} in inputs
    assert all(case.inputs["rate"] != "0" for case in cases if case.target_field == "balance")
    assert len({case.id for case in cases}) == len(cases)
