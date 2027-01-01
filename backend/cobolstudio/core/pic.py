"""PICTURE string parser: raw PIC text -> contracts Pic.

Supported symbols: 9 X A S V P, with repeat counts like 9(7). Rules and
error messages follow GnuCOBOL 3.1.2 (the oracle), checked by tests:
- X/A mixed with 9 is alphanumeric ("9X", "A9"); all A is alphabetic.
- S only at the start, V at most once, neither with A/X.
- Numeric fields hold at most 38 digits.
- The expanded PICTURE is capped at 65535 characters (CS9001), checked
  before any repeat is expanded.
- Leading P (PP99, VPP99) scales right of the point: digits=2, scale=4.
- Trailing P (99PP) needs a negative scale, which the contract forbids:
  CS9001. Edited pictures (Z * + - . , B 0 / $ CR DB) and N/1: CS9001.

Diagnostics: CS3001 invalid PICTURE, CS9001 unsupported.
"""

from __future__ import annotations

import re
from typing import Final

from cobolstudio.contracts.common import Diagnostic, Pic, SrcLoc

MAX_NUMERIC_DIGITS: Final = 38
MAX_PIC_LENGTH: Final = 65535
"""Studio cap on an expanded PICTURE, checked before expanding (#28)."""

_REPEAT = re.compile(r"(.)\((\d+)\)")
_SUPPORTED: Final = frozenset("9XASVP")
_EDITED_SYMBOLS: Final = frozenset("Z.,-+$0")
_EDITED_ALL: Final = frozenset("9VZ.,-+$0")
_P_PLACEMENT = re.compile(r"(P*)9+(P*)")


def expand_pic(raw: str) -> str:
    """Expand repeat counts like 9(5) -> 99999. Caller ensures valid syntax."""
    text = raw.upper()
    parts: list[str] = []
    pos = 0
    for match in _REPEAT.finditer(text):
        parts.append(text[pos : match.start()] + match.group(1) * int(match.group(2)))
        pos = match.end()
    parts.append(text[pos:])
    return "".join(parts)


def parse_pic(raw: str, src: SrcLoc | None = None) -> Pic | Diagnostic:
    """Parse a PICTURE string. Returns a Pic, or the Diagnostic explaining why not."""

    def invalid(message: str) -> Diagnostic:
        return Diagnostic(code="CS3001", severity="error", message=message, src=src)

    def unsupported(what: str) -> Diagnostic:
        return Diagnostic(code="CS9001", severity="error", message=f"unsupported: {what}", src=src)

    text = raw.upper()
    expanded_parts: list[str] = []
    pos = 0
    total = len(text)
    for match in _REPEAT.finditer(text):
        digits_text = match.group(2)
        count = int(digits_text) if len(digits_text) <= 9 else MAX_PIC_LENGTH + 1
        total += count - len(match.group(0))
        if total > MAX_PIC_LENGTH:
            return unsupported(f"PICTURE longer than {MAX_PIC_LENGTH} characters")
        if count == 0:
            return invalid("number or constant in parentheses must be greater than zero")
        expanded_parts.append(text[pos : match.start()] + match.group(1) * count)
        pos = match.end()
    expanded_parts.append(text[pos:])
    pic = "".join(expanded_parts)

    if "(" in pic or ")" in pic:
        return invalid(f"invalid repeat count in PICTURE {raw!r}")
    if not set(pic) <= _SUPPORTED:
        if set(pic) <= _EDITED_ALL and (set(pic) & _EDITED_SYMBOLS):
            return _parse_numeric_edited(raw, pic, invalid)
        return unsupported(f"PICTURE symbol(s) {''.join(sorted(set(pic) - _SUPPORTED))}")
    if pic.count("S") > 1 or ("S" in pic and not pic.startswith("S")):
        return invalid("S must be at start of PICTURE string")
    if pic.count("V") > 1:
        return invalid("V may only occur once in a PICTURE string")

    if "X" in pic or "A" in pic:
        if "S" in pic:
            return invalid("A or X cannot follow S")
        if "V" in pic:
            return invalid("V cannot follow A or X")
        if "P" in pic:
            return invalid("P cannot be used with A or X")
        category = "ALPHABETIC" if set(pic) == {"A"} else "ALPHANUMERIC"
        return Pic(raw=raw, category=category, digits=len(pic))

    digits = pic.count("9")
    if digits == 0:
        return invalid("PICTURE string must contain at least one of the set A, X and 9")
    if digits > MAX_NUMERIC_DIGITS:
        return invalid(f"numeric field cannot be larger than {MAX_NUMERIC_DIGITS} digits")

    p_count = pic.count("P")
    if p_count:
        body = pic.removeprefix("S")
        if "V" in body and body.index("V") > body.index("P"):
            return invalid("V cannot follow a P which is after the decimal point")
        placement = _P_PLACEMENT.fullmatch(body.replace("V", ""))
        if placement is None:
            return invalid("P must be at start or end of PICTURE string")
        if placement.group(1) and placement.group(2):
            return invalid(
                "a P which is before the decimal point cannot follow a P which is after the decimal point"
            )
        if placement.group(2):
            return unsupported("P after 9 (scaling left of the decimal point)")
        scale = p_count + digits
    else:
        scale = len(pic) - pic.index("V") - 1 if "V" in pic else 0

    return Pic(raw=raw, category="NUMERIC", digits=digits, scale=scale, signed=pic.startswith("S"))


def _parse_numeric_edited(raw: str, pic: str, invalid: object) -> Pic | Diagnostic:
    if pic.count(".") > 1:
        return invalid("decimal point '.' may only occur once in a PICTURE string")  # type: ignore[operator]
    if pic.count("V") > 1:
        return invalid("V may only occur once in a PICTURE string")  # type: ignore[operator]
    if "." in pic and "V" in pic:
        return invalid("'.' and 'V' cannot both appear in a PICTURE string")  # type: ignore[operator]
    display = pic.replace("V", "")
    if not display:
        return invalid("PICTURE string must contain at least one display position")  # type: ignore[operator]
    if "." in pic:
        scale = sum(1 for ch in pic[pic.index(".") + 1 :] if ch in "9Z")
    elif "V" in pic:
        scale = sum(1 for ch in pic[pic.index("V") + 1 :] if ch in "9Z")
    else:
        scale = 0
    signed = "-" in pic or "+" in pic
    return Pic(
        raw=raw,
        category="NUMERIC-EDITED",
        digits=len(display),
        scale=scale,
        signed=signed,
    )
