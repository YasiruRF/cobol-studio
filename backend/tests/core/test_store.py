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


def test_gnucobol_move_and_compute_results() -> None:
    # Each expectation is the DISPLAY output of the same statement in GnuCOBOL 3.x.
    small = _field("S9V99", 3, 2, True)
    assert _stored(small, "0.015", False) == (Decimal("0.01"), False)  # MOVE 0.015
    assert _stored(small, "-0.015", False) == (Decimal("-0.01"), False)  # MOVE -0.015
    assert _stored(small, "-1.23", False) == (Decimal("-1.23"), False)  # MOVE -1.23
    assert _stored(small, "10", False) == (Decimal("0.00"), True)  # MOVE 10
    assert _stored(small, "12.345", True) == (Decimal("2.35"), True)  # COMPUTE ROUNDED
    assert _stored(small, "-0.005", True) == (Decimal("-0.01"), False)  # COMPUTE ROUNDED
    assert _stored(_field("S9(3)V99", 5, 2, True), "1234.56", False) == (Decimal("234.56"), True)
    assert _stored(_field("9V99", 3, 2, False), "-1.23", False) == (Decimal("1.23"), False)
    packed = _field("S9(5)V99", 7, 2, True, "COMP-3", 4)
    assert _stored(packed, "100000.005", True) == (Decimal("0.01"), True)  # COMPUTE ROUNDED
    assert _stored(packed, "100001.00", False) == (Decimal("1.00"), True)  # ADD overflow
