"""Tests for numeric-edited PICTURE parsing and formatting (Z, ., ,, -, +, $, 0)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.common import Diagnostic, Pic
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.datamodel.store import format_numeric_edited
from cobolstudio.core.interpreter import run as interpret
from cobolstudio.core.pic import parse_pic


def _run(source: str) -> str:
    result = compile_bundle(SourceBundle(main="EDIT.cbl", files={"EDIT.cbl": source}))
    assert result.ok and result.program is not None, [d.model_dump() for d in result.diagnostics]
    trace = interpret(result.program)
    assert trace.outcome.status == "completed", trace.outcome
    return trace.outcome.stdout


@pytest.mark.parametrize(
    ("raw", "digits", "scale", "signed"),
    [
        ("Z(5)9.99", 9, 2, False),
        ("Z,ZZ9.99-", 9, 2, True),
        ("$$$,$$9.99", 10, 2, False),
        ("+9(4).99", 8, 2, True),
        ("999.99", 6, 2, False),
    ],
)
def test_parse_numeric_edited_metadata(raw: str, digits: int, scale: int, signed: bool) -> None:
    parsed = parse_pic(raw)
    assert isinstance(parsed, Pic)
    assert parsed.category == "NUMERIC-EDITED"
    assert parsed.digits == digits
    assert parsed.scale == scale
    assert parsed.signed is signed


@pytest.mark.parametrize(
    ("pattern", "value", "expected"),
    [
        ("Z(5)9.99", Decimal("123.45"), "   123.45"),
        ("Z(5)9.99", Decimal("0"), "     0.00"),
        ("Z,ZZ9.99-", Decimal("1234.50"), "1,234.50 "),
        ("Z,ZZ9.99-", Decimal("-42.50"), "   42.50-"),
        ("Z,ZZ9.99-", Decimal("0.50"), "    0.50 "),
        ("$$$,$$9.99", Decimal("12.34"), "    $12.34"),
        ("$$$,$$9.99", Decimal("1234.56"), " $1,234.56"),
        ("$$$", Decimal("0"), "   "),
        ("+++", Decimal("0"), "   "),
        ("---", Decimal("0"), "   "),
        ("+9(4).99", Decimal("7.5"), "+0007.50"),
        ("+9(4).99", Decimal("-7.5"), "-0007.50"),
        ("999.99", Decimal("5.2"), "005.20"),
    ],
)
def test_format_numeric_edited_cases(pattern: str, value: Decimal, expected: str) -> None:
    assert format_numeric_edited(pattern, value, rounded=False) == expected


def test_numeric_edited_rejects_dot_and_v_together() -> None:
    diag = parse_pic("ZZ9.V99")
    assert isinstance(diag, Diagnostic) and diag.code == "CS3001"


def test_numeric_edited_store_handles_non_numeric_string() -> None:
    from cobolstudio.contracts.layout import LayoutField
    from cobolstudio.core.datamodel.store import store

    pic = parse_pic("Z(4)9.99")
    assert isinstance(pic, Pic)
    field = LayoutField(name="ED", path="ED", level=1, offset=0, length=8, usage="DISPLAY", pic=pic)
    raw, size_error = store(field, "ABC", rounded=False)
    assert raw == b" " * 8
    assert size_error is False


def test_numeric_edited_end_to_end_display() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. EDITDEMO.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 AMT        PIC S9(5)V99 VALUE -1234.56.
01 DISP-AMT   PIC Z(4)9.99-.
01 DISP-MONEY PIC $$$,$$9.99.
01 TXT-OUT    PIC X(10).
PROCEDURE DIVISION.
    MOVE AMT TO DISP-AMT.
    MOVE 1234.56 TO DISP-MONEY.
    MOVE DISP-MONEY TO TXT-OUT.
    DISPLAY "[" DISP-AMT "]".
    DISPLAY "[" TXT-OUT "]".
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["[ 1234.56-]", "[ $1,234.56]"]
