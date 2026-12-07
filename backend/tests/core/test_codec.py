"""Byte codec for DISPLAY, COMP and COMP-3 (D-01).

ASCII trailing overpunch and packed sign nibbles C/D/F match the project
spec in docs/plan.md (GnuCOBOL's ASCII defaults). COMP is big-endian.
"""

from decimal import Decimal

from cobolstudio.contracts.common import Pic, PicCategory, Usage
from cobolstudio.contracts.layout import LayoutField
from cobolstudio.core.datamodel.codec import decode, encode


def _field(
    raw: str,
    digits: int,
    scale: int,
    signed: bool,
    usage: Usage,
    length: int,
    category: PicCategory = "NUMERIC",
) -> LayoutField:
    return LayoutField(
        path="R.F",
        name="F",
        level=5,
        offset=0,
        length=length,
        usage=usage,
        pic=Pic(raw=raw, category=category, digits=digits, scale=scale, signed=signed),
    )


def test_display_trailing_overpunch() -> None:
    field = _field("S999", 3, 0, True, "DISPLAY", 3)
    assert encode(Decimal(123), field) == b"12C"
    assert encode(Decimal(-123), field) == b"12L"
    assert decode(b"12C", field) == Decimal(123)
    assert decode(b"12L", field) == Decimal(-123)
    assert decode(b"123", field) == Decimal(123)


def test_display_unsigned_and_implied_decimal() -> None:
    plain = _field("9(4)", 4, 0, False, "DISPLAY", 4)
    assert encode(Decimal(42), plain) == b"0042"
    assert decode(b"0042", plain) == Decimal(42)

    scaled = _field("S9(7)V99", 9, 2, True, "DISPLAY", 9)
    raw = encode(Decimal("12.34"), scaled)
    assert decode(raw, scaled) == Decimal("12.34")
    assert decode(encode(Decimal("-12.34"), scaled), scaled) == Decimal("-12.34")


def test_comp_big_endian() -> None:
    field = _field("S9(4)", 4, 0, True, "COMP", 2)
    assert encode(Decimal(1234), field) == b"\x04\xd2"
    assert encode(Decimal(-1), field) == b"\xff\xff"
    assert decode(b"\x04\xd2", field) == Decimal(1234)
    assert decode(b"\xff\xff", field) == Decimal(-1)


def test_comp3_sign_nibbles() -> None:
    field = _field("S9(4)", 4, 0, True, "COMP-3", 3)
    assert encode(Decimal(1234), field).hex() == "01234c"
    assert encode(Decimal(-1234), field).hex() == "01234d"
    assert decode(bytes.fromhex("01234c"), field) == Decimal(1234)
    assert decode(bytes.fromhex("01234d"), field) == Decimal(-1234)

    money = _field("S9(7)V99", 9, 2, True, "COMP-3", 5)
    assert decode(encode(Decimal("-1000.33"), money), money) == Decimal("-1000.33")

    unsigned = _field("9(4)", 4, 0, False, "COMP-3", 3)
    assert encode(Decimal(1234), unsigned).hex() == "01234f"


def test_pic_x_roundtrip() -> None:
    field = _field("X(4)", 4, 0, False, "DISPLAY", 4, "ALPHANUMERIC")
    assert encode("AB", field) == b"AB  "
    assert decode(b"AB  ", field) == "AB  "
