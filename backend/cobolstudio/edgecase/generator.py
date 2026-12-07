"""Deterministic boundary cases from a record layout and a mapping."""

from __future__ import annotations

from decimal import Decimal

from cobolstudio.contracts.edgecase import FieldMapping, Mapping, TestCase
from cobolstudio.contracts.layout import LayoutField, RecordLayout


def generate(
    layout: RecordLayout,
    mapping: Mapping,
    seed: int = 0,
    max_cases: int = 500,
) -> list[TestCase]:
    """Same (layout, mapping, seed) always returns the same list, capped at max_cases."""
    by_path = {field.path: field for field in layout.fields}
    targets: list[tuple[FieldMapping, LayoutField]] = []
    defaults: dict[str, str] = {}
    for mapped in mapping.fields:
        if mapped.direction != "in":
            continue
        field = by_path.get(mapped.cobol_path)
        if field is None or field.is_group or field.pic is None or field.redefines:
            continue
        defaults[mapped.json_path] = _default(field)
        targets.append((mapped, field))

    cases: list[TestCase] = []
    for mapped, field in targets:
        for rule, value in _boundaries(field):
            if len(cases) >= max_cases:
                return cases
            inputs = dict(defaults)
            inputs[mapped.json_path] = value
            cases.append(
                TestCase(
                    id=f"c{seed}-{len(cases):04d}",
                    origin="boundary",
                    rule=rule,
                    description=f"{field.name} {rule}",
                    target_field=mapped.json_path,
                    inputs=inputs,
                )
            )
    return cases


def _default(field: LayoutField) -> str:
    pic = field.pic
    if pic is None or pic.category != "NUMERIC":
        return ""
    return "0"


def _fmt(value: Decimal) -> str:
    return format(value, "f")


def _boundaries(field: LayoutField) -> list[tuple[str, str]]:
    pic = field.pic
    assert pic is not None
    if pic.category != "NUMERIC":
        text = "X" * pic.digits
        return [
            ("max-length", text),
            ("over-length", text + "X"),
            ("all-9s", "9" * pic.digits),
        ]

    scale = pic.scale
    quantum = Decimal(10) ** -scale
    limit = (Decimal(10) ** pic.digits - 1) / (Decimal(10) ** scale)
    half = Decimal(5) * (Decimal(10) ** -(scale + 1))
    zero = Decimal(0).quantize(quantum) if scale else Decimal(0)
    rules = [
        ("zero", _fmt(zero)),
        ("pos-min", _fmt(quantum)),
        ("pos-max", _fmt(limit)),
        ("max+1", _fmt(limit + quantum)),
        ("round-half", _fmt(half)),
        ("all-9s", _fmt(limit)),
    ]
    if pic.signed:
        rules.extend(
            [
                ("neg-min", _fmt(-quantum)),
                ("neg-max", _fmt(-limit)),
                ("neg-max+1", _fmt(-(limit + quantum))),
                ("neg-round-half", _fmt(-half)),
                ("neg-zero", "-" + _fmt(zero)),
            ]
        )
    return rules
