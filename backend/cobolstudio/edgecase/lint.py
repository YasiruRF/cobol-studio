"""Static checks for risky COBOL-to-JSON mappings."""

from __future__ import annotations

from typing import Literal

from cobolstudio.contracts.edgecase import FieldMapping, LintFinding, Mapping
from cobolstudio.contracts.layout import LayoutField, RecordLayout


def lint(layout: RecordLayout, mapping: Mapping) -> list[LintFinding]:
    fields = {field.path: field for field in layout.fields}
    for record in (mapping.input_layout, mapping.output_layout):
        for field in record.fields:
            fields.setdefault(field.path, field)

    findings: list[LintFinding] = []
    for mapped in mapping.fields:
        field = fields.get(mapped.cobol_path)
        if field is None or field.pic is None or field.is_group:
            continue
        findings.extend(_rules(field, mapped))
    return findings


def _rules(field: LayoutField, mapped: FieldMapping) -> list[LintFinding]:
    pic = field.pic
    assert pic is not None
    found: list[LintFinding] = []

    def add(rule: str, severity: Literal["high", "medium", "low"], message: str) -> None:
        found.append(
            LintFinding(
                rule=rule,
                severity=severity,
                cobol_path=mapped.cobol_path,
                json_path=mapped.json_path,
                message=message,
            )
        )

    if field.usage == "COMP-3" and mapped.json_type == "number":
        add(
            "COMP3_TO_FLOAT",
            "high",
            f"COMP-3 {pic.raw} mapped to a JSON number the candidate may parse as float",
        )
    if pic.scale > 0 and mapped.json_type == "integer":
        add(
            "SCALE_TO_INT",
            "high",
            f"{pic.raw} has {pic.scale} implied decimals but is mapped to an integer",
        )
    if pic.signed and mapped.json_type == "integer":
        add(
            "SIGN_DROPPED",
            "high",
            f"signed {pic.raw} mapped to an integer; the sign is not represented",
        )
    if pic.category != "NUMERIC" and mapped.json_type != "string":
        add(
            "LENGTH_MISMATCH",
            "medium",
            f"PIC {pic.raw} ({pic.digits} chars) is not mapped to a string",
        )
    if pic.scale > 0 and mapped.json_type == "number" and field.usage != "COMP-3":
        add(
            "IMPLIED_DECIMAL",
            "medium",
            f"{pic.raw} keeps {pic.scale} implied decimals; a JSON number can drop them",
        )
    return found
