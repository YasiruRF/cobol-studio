"""Compare one reference execution with one candidate execution."""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal, InvalidOperation

from cobolstudio.contracts.edgecase import (
    CaseResult,
    Discrepancy,
    DiscrepancyClass,
    Execution,
    Mapping,
    RunSummary,
    TestCase,
)
from cobolstudio.contracts.layout import LayoutField


def judge(
    case: TestCase,
    reference: Execution,
    candidate: Execution,
    mapping: Mapping,
    seq: int,
) -> tuple[CaseResult, int]:
    discrepancies: list[Discrepancy] = []
    if reference.status != "ok" or candidate.status != "ok":
        kind: DiscrepancyClass = (
            "CRASH"
            if reference.status in ("crash", "timeout") or candidate.status in ("crash", "timeout")
            else "FORMAT"
        )
        field = next((item.json_path for item in mapping.fields if item.direction == "out"), "output")
        discrepancies.append(
            _disc(
                seq,
                case.id,
                field,
                _first(reference),
                _first(candidate),
                kind,
                _status_detail(reference, candidate),
            )
        )
        seq += 1
        return (
            CaseResult(
                case_id=case.id,
                reference=reference,
                candidate=candidate,
                verdict="error",
                discrepancies=discrepancies,
            ),
            seq,
        )

    fields = {field.path: field for field in mapping.output_layout.fields}
    for mapped in mapping.fields:
        if mapped.direction != "out":
            continue
        expected = (reference.outputs or {}).get(mapped.json_path)
        actual = (candidate.outputs or {}).get(mapped.json_path)
        field = fields.get(mapped.cobol_path)
        if field is not None and field.pic is not None:
            numeric = field.pic.category == "NUMERIC"
        else:
            numeric = mapped.json_type in ("number", "integer")
        if _same(expected, actual, numeric):
            continue
        kind, detail = classify(expected, actual, field)
        discrepancies.append(_disc(seq, case.id, mapped.json_path, expected, actual, kind, detail))
        seq += 1

    verdict = "match" if not discrepancies else "mismatch"
    return (
        CaseResult(
            case_id=case.id,
            reference=reference,
            candidate=candidate,
            verdict=verdict,
            discrepancies=discrepancies,
        ),
        seq,
    )


def classify(
    expected: str | None,
    actual: str | None,
    field: LayoutField | None,
) -> tuple[DiscrepancyClass, str]:
    if expected is None or actual is None:
        return "FORMAT", "one side did not return a value"
    try:
        exp = Decimal(expected)
        act = Decimal(actual)
    except InvalidOperation:
        return "FORMAT", f"non-numeric outputs differ ({expected!r} vs {actual!r})"
    if not exp.is_finite() or not act.is_finite():
        return "FORMAT", f"non-finite numeric output ({expected!r} vs {actual!r})"
    if exp != 0 and act != 0 and (exp < 0) != (act < 0):
        return "SIGN", f"sign differs: reference {expected}, candidate {actual}"

    pic = field.pic if field is not None else None
    if pic is None or pic.category != "NUMERIC":
        return "FORMAT", f"values differ ({expected} vs {actual})"

    quantum = Decimal(10) ** -pic.scale
    maximum = (Decimal(10) ** pic.digits - 1) / (Decimal(10) ** pic.scale)
    if abs(act) > maximum and _truncated(act, pic.digits, pic.scale) == exp:
        detail = f"high-order digits of {actual} must be dropped to fit {pic.raw}; COBOL kept {expected}"
        return "TRUNCATION", detail
    if abs(exp) > maximum and _truncated(exp, pic.digits, pic.scale) == act:
        detail = f"{expected} does not fit {pic.raw}; candidate dropped its high-order digits to {actual}"
        return "TRUNCATION", detail
    if abs(exp) > maximum or abs(act) > maximum:
        return "OVERFLOW", f"value does not fit in {pic.raw} ({expected} vs {actual})"
    if abs(exp - act) == quantum:
        return (
            "ROUNDING",
            f"off by one unit ({quantum}): reference {expected}, candidate {actual}",
        )
    if exp.quantize(quantum, rounding=ROUND_DOWN) == act.quantize(quantum, rounding=ROUND_DOWN):
        return "PRECISION", f"same value at scale {pic.scale}, extra digits differ ({expected} vs {actual})"
    return "PRECISION", f"numeric values differ ({expected} vs {actual})"


def summarize(results: list[CaseResult]) -> RunSummary:
    matched = mismatched = errored = 0
    by_class: dict[DiscrepancyClass, int] = {}
    for result in results:
        if result.verdict == "match":
            matched += 1
        elif result.verdict == "mismatch":
            mismatched += 1
        else:
            errored += 1
        for item in result.discrepancies:
            by_class[item.klass] = by_class.get(item.klass, 0) + 1
    return RunSummary(
        total=len(results),
        matched=matched,
        mismatched=mismatched,
        errored=errored,
        by_class=by_class,
    )


def _truncated(value: Decimal, digits: int, scale: int) -> Decimal:
    factor = Decimal(10) ** scale
    scaled = int((value * factor).to_integral_value(rounding=ROUND_DOWN))
    sign = -1 if scaled < 0 else 1
    scaled = sign * (abs(scaled) % (10**digits))
    number = Decimal(scaled) / factor
    if scale:
        return number.quantize(Decimal(10) ** -scale)
    return number


def _same(expected: str | None, actual: str | None, numeric: bool) -> bool:
    """Equal outputs. Only numeric fields compare by value ("1.50" == "1.5"), see #35."""
    if expected == actual:
        return True
    if expected is None or actual is None or not numeric:
        return False
    try:
        return Decimal(expected) == Decimal(actual)
    except InvalidOperation:
        return False


def _disc(
    seq: int,
    case_id: str,
    field: str,
    expected: str | None,
    actual: str | None,
    kind: DiscrepancyClass,
    detail: str,
) -> Discrepancy:
    return Discrepancy(
        id=f"d-{seq:04d}",
        case_id=case_id,
        field=field,
        expected=expected,
        actual=actual,
        klass=kind,
        detail=detail,
    )


def _first(execution: Execution) -> str | None:
    if not execution.outputs:
        return None
    return next(iter(execution.outputs.values()))


def _status_detail(reference: Execution, candidate: Execution) -> str:
    return (
        f"reference {reference.status}, candidate {candidate.status}. "
        f"{reference.stderr or candidate.stderr}".strip()
    )
