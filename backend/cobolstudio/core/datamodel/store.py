"""COBOL MOVE / arithmetic store: truncation, ROUNDED, unsigned sign strip.

ROUNDED is half away from zero. Without it, extra digits are truncated
toward zero. A value that does not fit returns the low-order digits and
size_error=True; the caller decides whether to keep those bytes.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, localcontext

from cobolstudio.contracts.layout import LayoutField

from .codec import encode, exact_context


def store(target: LayoutField, value: Decimal | str, rounded: bool) -> tuple[bytes, bool]:
    pic = target.pic
    if pic is None or pic.category != "NUMERIC":
        text = value if isinstance(value, str) else format(value, "f")
        raw = text.encode("ascii", errors="replace")[: target.length]
        return raw.ljust(target.length, b" "), False

    number = value if isinstance(value, Decimal) else Decimal(str(value))
    with localcontext(exact_context(number, pic.scale)):
        quantum = Decimal(10) ** -pic.scale
        rounding = ROUND_HALF_UP if rounded else ROUND_DOWN
        number = number.quantize(quantum, rounding=rounding)
        if not pic.signed and number < 0:
            number = -number

        scaled = number.scaleb(pic.scale)
        limit = Decimal(10) ** pic.digits
        size_error = abs(scaled) >= limit
        if size_error:
            scaled = scaled % limit  # keeps the sign; drops high-order digits
            number = scaled.scaleb(-pic.scale)
    return encode(number, target), size_error
