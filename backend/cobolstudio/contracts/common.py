"""Shared building blocks used by every contract.

Rules (see docs/contracts.md):
- Numbers that carry COBOL values are ALWAYS decimal strings, never floats.
- Raw storage bytes are lowercase hex strings.
- Models forbid unknown fields so drift fails loudly.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACTS_VERSION = "0.4.0"

DecimalStr = str
"""A decimal number as text, e.g. "-1234.50". Parse with decimal.Decimal."""

HexStr = str
"""Raw bytes as lowercase hex, e.g. "01234c" for COMP-3 +1234."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SrcLoc(Strict):
    """A location in ORIGINAL source (after COPY expansion, mapped back)."""

    file: str
    line: int = Field(ge=1)
    col: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)


Usage = Literal["DISPLAY", "COMP", "COMP-3"]
PicCategory = Literal["NUMERIC", "ALPHANUMERIC", "ALPHABETIC", "NUMERIC-EDITED"]


class Pic(Strict):
    """Parsed PICTURE clause. Example: raw="S9(7)V99" -> digits=9, scale=2, signed=True."""

    raw: str
    category: PicCategory
    digits: int = Field(ge=1, description="Numeric: total digits. Alphanumeric: characters.")
    scale: int = Field(default=0, ge=0, description="Digits after the implied decimal point (V).")
    signed: bool = False


Severity = Literal["error", "warning", "info"]


class Diagnostic(Strict):
    code: str = Field(description="Stable code, e.g. 'CS1001'. Listed in docs/contracts.md.")
    severity: Severity
    message: str
    src: SrcLoc | None = None
    hint: str | None = None
