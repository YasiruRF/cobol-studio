"""COBOL MOVE / arithmetic store: truncation, ROUNDED, unsigned sign strip.

ROUNDED is half away from zero. Without it, extra digits are truncated
toward zero. A value that does not fit returns the low-order digits and
size_error=True; the caller decides whether to keep those bytes.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, localcontext

from cobolstudio.contracts.layout import LayoutField

from .codec import encode, exact_context


def _expand_pic(raw: str) -> str:
    import re

    text = raw.upper()
    parts: list[str] = []
    pos = 0
    for match in re.finditer(r"(.)\((\d+)\)", text):
        parts.append(text[pos : match.start()] + match.group(1) * int(match.group(2)))
        pos = match.end()
    parts.append(text[pos:])
    return "".join(parts)


def format_numeric_edited(pattern: str, value: Decimal, rounded: bool) -> str:
    """Format a Decimal into a COBOL numeric-edited DISPLAY string (Z . , - + $ 0)."""
    pic = _expand_pic(pattern).replace("V", "")
    negative = value < 0
    if "." in pic:
        int_pat, frac_pat = pic.split(".", 1)
    else:
        int_pat, frac_pat = pic, ""

    scale = sum(1 for ch in frac_pat if ch in "9Z")
    with localcontext(exact_context(value, scale)):
        quantum = Decimal(10) ** -scale
        rounding = ROUND_HALF_UP if rounded else ROUND_DOWN
        mag = abs(value).quantize(quantum, rounding=rounding)
        scaled_int = int(mag.scaleb(scale))

    # Count digit positions in integer part: 9, Z, plus floating $, +, - (all but leading one if >1).
    def _is_floating(pat: str, sym: str) -> bool:
        return pat.count(sym) > 1

    floating_sym = next((s for s in ("$", "+", "-") if _is_floating(int_pat, s)), None)
    frac_digits = f"{scaled_int % (10**scale):0{scale}d}" if scale > 0 else ""
    int_value = scaled_int // (10**scale) if scale > 0 else scaled_int

    int_slots = [
        i for i, ch in enumerate(int_pat) if ch in "9Z" or (floating_sym is not None and ch == floating_sym)
    ]
    # A floating symbol reserves its leftmost position for the symbol itself (when >0 digits).
    digit_slots = int_slots[1:] if floating_sym is not None and len(int_slots) > 1 else int_slots
    int_digits_str = f"{int_value:0{len(digit_slots)}d}"[-len(digit_slots) :] if digit_slots else ""
    slot_map = dict(zip(digit_slots, int_digits_str, strict=False))

    out: list[str] = []
    significant = False
    for i, ch in enumerate(int_pat):
        if i in slot_map:
            d = slot_map[i]
            if ch == "9":
                out.append(d)
                significant = True
            elif ch == "Z":
                if d != "0" or significant:
                    out.append(d)
                    significant = True
                else:
                    out.append(" ")
            else:  # floating symbol slot with digit
                if d != "0" or significant:
                    out.append(d)
                    significant = True
                else:
                    out.append(" ")
        elif floating_sym is not None and ch == floating_sym:
            # Reserved leftmost floating position (placed just left of first non-space below).
            out.append(" ")
        elif ch == ",":
            out.append("," if significant else " ")
        elif ch == "0":
            out.append("0")
        elif ch == "$":
            out.append("$")
        elif ch == "-":
            out.append("-" if negative else " ")
        elif ch == "+":
            out.append("-" if negative else "+")
        else:
            out.append(ch)

    if floating_sym is not None:
        first_non_space = next((idx for idx, c in enumerate(out) if c != " "), len(out))
        place_at = max(0, first_non_space - 1)
        out[place_at] = _float_char(floating_sym, negative)

    if "." in pic:
        out.append(".")

    fi = 0
    for ch in frac_pat:
        if ch in "9Z":
            d = frac_digits[fi] if fi < len(frac_digits) else "0"
            fi += 1
            out.append(d if ch == "9" or (d != "0" or significant) else " ")
        elif ch == "-":
            out.append("-" if negative else " ")
        elif ch == "+":
            out.append("-" if negative else "+")
        elif ch == "0":
            out.append("0")
        else:
            out.append(ch)

    return "".join(out)[: len(pic)].ljust(len(pic), " ")


def _float_char(sym: str, negative: bool) -> str:
    if sym == "$":
        return "$"
    if sym == "-":
        return "-" if negative else " "
    return "-" if negative else "+"


def store(target: LayoutField, value: Decimal | str, rounded: bool) -> tuple[bytes, bool]:
    pic = target.pic
    if pic is not None and pic.category == "NUMERIC-EDITED":
        if isinstance(value, str) and value.strip() == "":
            return b" " * target.length, False
        number = value if isinstance(value, Decimal) else Decimal(str(value))
        formatted = format_numeric_edited(pic.raw, number, rounded)
        return formatted.encode("ascii", errors="replace")[: target.length], False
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
