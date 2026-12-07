"""MOVE and arithmetic store semantics (D-02)."""

from decimal import Decimal

from cobolstudio.contracts.common import Pic, PicCategory, Usage
from cobolstudio.contracts.layout import LayoutField
from cobolstudio.core.datamodel.codec import decode
from cobolstudio.core.datamodel.store import store


def _field(
    raw: str,
    digits: int,
    scale: int,
    signed: bool,
    usage: Usage = "DISPLAY",
    length: int | None = None,
    category: PicCategory = "NUMERIC",
) -> LayoutField:
    size = length if length is not None else digits
    return LayoutField(
        path="R.F",
        name="F",
        level=5,
        offset=0,
        length=size,
        usage=usage,
        pic=Pic(raw=raw, category=category, digits=digits, scale=scale, signed=signed),
    )


def _stored(field: LayoutField, value: str, rounded: bool) -> tuple[Decimal | str, bool]:
    raw, size_error = store(field, Decimal(value), rounded)
    return decode(raw, field), size_error


def test_rounding_half_away_from_zero() -> None:
    field = _field("S9V99", 3, 2, True)
    assert _stored(field, "0.005", True) == (Decimal("0.01"), False)
    assert _stored(field, "0.005", False) == (Decimal("0.00"), False)
    assert _stored(field, "-0.005", True) == (Decimal("-0.01"), False)
    assert _stored(field, "-0.005", False) == (Decimal("0.00"), False)


def test_unsigned_strips_sign_without_size_error() -> None:
    field = _field("9(3)V99", 5, 2, False)
    assert _stored(field, "-1.50", False) == (Decimal("1.50"), False)


def test_overflow_with_and_without_rounded() -> None:
    field = _field("S9(3)V99", 5, 2, True)
    value, size_error = _stored(field, "1000", False)
    assert size_error is True
    assert value == Decimal("0.00")

    rounded, rounded_error = _stored(field, "999.995", True)
    assert rounded_error is True
    assert rounded == Decimal("0.00")

    kept, kept_error = _stored(field, "999.999", False)
    assert kept_error is False
    assert kept == Decimal("999.99")


def test_alphanumeric_pad_and_truncate() -> None:
    field = _field("X(3)", 3, 0, False, category="ALPHANUMERIC")
    assert store(field, "A", False) == (b"A  ", False)
    assert store(field, "HELLO", False) == (b"HEL", False)
