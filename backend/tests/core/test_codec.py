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


def test_display_trailing_sign_gnucobol() -> None:
    # GnuCOBOL 3.x ASCII default, verified with DISPLAY of a group holding
    # PIC S9V99 VALUE 1.23 / -1.23 / -1.20: bytes "123", "12s", "12p".
    field = _field("S9V99", 3, 2, True, "DISPLAY", 3)
    assert encode(Decimal("1.23"), field) == b"123"
    assert encode(Decimal("-1.23"), field) == b"12s"
    assert encode(Decimal("-1.20"), field) == b"12p"
    assert decode(b"12s", field) == Decimal("-1.23")
    assert decode(b"12p", field) == Decimal("-1.20")
    # IBM-style overpunch is still accepted on input.
    assert decode(b"12C", field) == Decimal("1.23")
    assert decode(b"12L", field) == Decimal("-1.23")


def test_extra_decimals_are_truncated_not_rounded() -> None:
    # GnuCOBOL: MOVE 0.015 TO PIC S9V99 gives +0.01; MOVE -0.015 gives -0.01.
    field = _field("S9V99", 3, 2, True, "DISPLAY", 3)
    assert decode(encode(Decimal("0.015"), field), field) == Decimal("0.01")
    assert decode(encode(Decimal("-0.015"), field), field) == Decimal("-0.01")
    packed = _field("S9V99", 3, 2, True, "COMP-3", 2)
    assert decode(encode(Decimal("0.019"), packed), packed) == Decimal("0.01")


def test_gnucobol_packed_and_binary_bytes() -> None:
    # GnuCOBOL dump: S9(7)V99 COMP-3 -123.40 -> 00 00 12 34 0d,
    # 9V999 COMP-3 1.25 -> 01 25 0f, S9(4) COMP -2 -> ff fe, S9(9) COMP 258 -> 00 00 01 02.
    assert encode(Decimal("-123.40"), _field("S9(7)V99", 9, 2, True, "COMP-3", 5)).hex() == "000012340d"
    assert encode(Decimal("1.25"), _field("9V999", 4, 3, False, "COMP-3", 3)).hex() == "01250f"
    assert encode(Decimal(-2), _field("S9(4)", 4, 0, True, "COMP", 2)).hex() == "fffe"
    assert encode(Decimal(258), _field("S9(9)", 9, 0, True, "COMP", 4)).hex() == "00000102"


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
