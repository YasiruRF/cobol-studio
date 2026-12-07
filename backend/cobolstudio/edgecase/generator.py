"""Deterministic boundary cases from a record layout and a mapping."""

from __future__ import annotations

from decimal import Decimal

from cobolstudio.contracts.edgecase import FieldMapping, Mapping, TestCase
from cobolstudio.contracts.layout import LayoutField, RecordLayout

# Small values whose products land on half units (9.00 * 0.125 = 1.125),
# where half-even, float and truncating ports part ways with COBOL ROUNDED.
_INTERESTING = ("1", "3", "9", "0.5", "0.25", "0.125", "0.375")


def generate(
    layout: RecordLayout,
    mapping: Mapping,
    seed: int = 0,
    max_cases: int = 500,
) -> list[TestCase]:
    """Same (layout, mapping, seed) always returns the same list, capped at max_cases.

    First every boundary of each input field (others held at a typical value),
    then every pair of numeric inputs over a small grid of interesting values.
    """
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

    planned: list[tuple[str, str, str, dict[str, str]]] = []
    for mapped, field in targets:
        for rule, value in _boundaries(field):
            planned.append((rule, f"{field.name} {rule}", mapped.json_path, {mapped.json_path: value}))
    numeric = [(mapped, field) for mapped, field in targets if _interesting(field)]
    for i, (first, first_field) in enumerate(numeric):
        for second, second_field in numeric[i + 1 :]:
            for a in _interesting(first_field):
                for b in _interesting(second_field):
                    planned.append(
                        (
                            "pair",
                            f"{first_field.name}={a} {second_field.name}={b}",
                            first.json_path,
                            {first.json_path: a, second.json_path: b},
                        )
                    )

    cases: list[TestCase] = []
    for rule, description, target, values in planned[:max_cases]:
        cases.append(
            TestCase(
                id=f"c{seed}-{len(cases):04d}",
                origin="boundary",
                rule=rule,
                description=description,
                target_field=target,
                inputs=defaults | values,
            )
        )
    return cases


def _default(field: LayoutField) -> str:
    pic = field.pic
    if pic is None or pic.category != "NUMERIC":
        return ""
    values = _interesting(field)
    return values[0] if values else "0"


def _interesting(field: LayoutField) -> list[str]:
    """Grid values that the PIC holds exactly, formatted at its scale."""
    pic = field.pic
    if pic is None or pic.category != "NUMERIC" or pic.scale < 0:
        return []
    quantum = Decimal(10) ** -pic.scale
    limit = (Decimal(10) ** pic.digits - 1) / (Decimal(10) ** pic.scale)
    out: list[str] = []
    for text in _INTERESTING:
        value = Decimal(text)
        if value <= limit and value == value.quantize(quantum):
            out.append(_fmt(value.quantize(quantum)))
    return out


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
