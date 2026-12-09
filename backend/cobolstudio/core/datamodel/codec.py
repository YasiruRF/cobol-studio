"""Encode and decode COBOL field bytes. Never uses float.

DISPLAY signed values use GnuCOBOL's ASCII trailing sign: a positive
value keeps a plain digit, a negative one stores 0x70 + digit (`p`..`y`).
Decoding also accepts the IBM-style overpunch (`{A..I` / `}J..R`).
COMP is big-endian two's complement, as specified in docs/plan.md.
COMP-3 is packed BCD with sign nibble C (positive), D (negative) or
F (unsigned). Extra decimal places are truncated, as COBOL MOVE does.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, Context, Decimal, localcontext

from cobolstudio.contracts.common import Pic
from cobolstudio.contracts.layout import LayoutField

_GNU_NEG = b"pqrstuvwxy"
_IBM_POS = b"{ABCDEFGHI"
_IBM_NEG = b"}JKLMNOPQR"
_POS_OF = {byte: i for i, byte in enumerate(_IBM_POS)}
_NEG_OF = {byte: i for i, byte in enumerate(_IBM_NEG)} | {byte: i for i, byte in enumerate(_GNU_NEG)}


def encode(value: Decimal | str, field: LayoutField) -> bytes:
    """Pack a value into exactly field.length bytes."""
    pic = _pic(field)
    if pic.category != "NUMERIC":
        return _encode_alpha(value, field.length)
    scaled = _scaled(value, pic)
    if pic.signed is False and scaled < 0:
        scaled = -scaled
    _fit(scaled, pic.digits)
    if field.usage == "COMP":
        return _encode_comp(scaled, field.length, pic.signed)
    if field.usage == "COMP-3":
        return _encode_comp3(scaled, field.length, pic)
    return _encode_display(scaled, pic)


def decode(raw: bytes, field: LayoutField) -> Decimal | str:
    """Unpack field bytes into a Decimal (numeric) or str (alpha)."""
    if len(raw) != field.length:
        raise ValueError(f"{field.path}: expected {field.length} bytes, got {len(raw)}")
    pic = _pic(field)
    if pic.category != "NUMERIC":
        return raw.decode("ascii", errors="replace")
    if field.usage == "COMP":
        scaled = int.from_bytes(raw, "big", signed=pic.signed)
    elif field.usage == "COMP-3":
        scaled = _decode_comp3(raw, pic.signed)
    else:
        scaled = _decode_display(raw, pic)
    return _unscale(scaled, pic.scale)


def _pic(field: LayoutField) -> Pic:
    if field.pic is None:
        raise ValueError(f"{field.path}: no PICTURE")
    return field.pic


def exact_context(number: Decimal, scale: int) -> Context:
    """A decimal context wide enough that scaling ``number`` by ``scale`` never rounds (#27).

    The default context keeps 28 digits; PICs go up to 38 digits plus scale.
    """
    context = Context(prec=max(64, number.adjusted() + scale + 8))
    return context


def _scaled(value: Decimal | str, pic: Pic) -> int:
    try:
        number = value if isinstance(value, Decimal) else Decimal(value)
    except Exception as exc:
        raise ValueError(f"not a decimal: {value!r}") from exc
    with localcontext(exact_context(number, pic.scale)):
        return int(number.scaleb(pic.scale).to_integral_value(rounding=ROUND_DOWN))


def _fit(scaled: int, digits: int) -> None:
    if abs(scaled) >= 10**digits:
        raise ValueError(f"value does not fit in {digits} digits")


def _unscale(scaled: int, scale: int) -> Decimal:
    with localcontext(Context(prec=max(64, len(str(abs(scaled))) + scale + 8))):
        number = Decimal(scaled).scaleb(-scale)
        if scale == 0:
            return number
        return number.quantize(Decimal(10) ** -scale)


def _encode_alpha(value: Decimal | str, length: int) -> bytes:
    text = value if isinstance(value, str) else format(value, "f")
    raw = text.encode("ascii", errors="replace")[:length]
    return raw.ljust(length, b" ")


def _encode_display(scaled: int, pic: Pic) -> bytes:
    negative = scaled < 0
    digits = f"{abs(scaled):0{pic.digits}d}"
    body = bytearray(digits.encode("ascii"))
    if pic.signed and negative:
        body[-1] = _GNU_NEG[int(digits[-1])]
    return bytes(body)


def _decode_display(raw: bytes, pic: Pic) -> int:
    chars = bytearray(raw)
    sign = 1
    if pic.signed or chars[-1] not in b"0123456789":
        last = chars[-1]
        if last in _NEG_OF:
            sign = -1
            chars[-1] = ord("0") + _NEG_OF[last]
        elif last in _POS_OF:
            chars[-1] = ord("0") + _POS_OF[last]
        elif last not in b"0123456789":
            raise ValueError(f"bad DISPLAY sign byte: {last:#x}")
    text = chars.decode("ascii")
    if not text.isdigit():
        raise ValueError(f"bad DISPLAY digits: {raw!r}")
    return sign * int(text)


def _encode_comp(scaled: int, length: int, signed: bool) -> bytes:
    return scaled.to_bytes(length, "big", signed=signed)


def _encode_comp3(scaled: int, length: int, pic: Pic) -> bytes:
    digits = f"{abs(scaled):0{length * 2 - 1}d}"
    sign = (0xD if scaled < 0 else 0xC) if pic.signed else 0xF
    nibbles = [int(ch) for ch in digits]
    nibbles.append(sign)
    out = bytearray()
    for i in range(0, len(nibbles), 2):
        out.append((nibbles[i] << 4) | nibbles[i + 1])
    return bytes(out)


def _decode_comp3(raw: bytes, signed: bool) -> int:
    nibbles: list[int] = []
    for byte in raw:
        nibbles.append(byte >> 4)
        nibbles.append(byte & 0x0F)
    sign_nibble = nibbles.pop()
    if any(n > 9 for n in nibbles):
        raise ValueError(f"bad COMP-3 digits: {raw.hex()}")
    if sign_nibble in (0xD, 0xB):
        sign = -1
    elif sign_nibble in (0xC, 0xF, 0xA):
        sign = 1
    else:
        raise ValueError(f"bad COMP-3 sign nibble: {sign_nibble:#x}")
    if not signed:
        sign = 1
    return sign * int("".join(str(n) for n in nibbles) or "0")
