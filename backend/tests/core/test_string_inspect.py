"""Tests for STRING and INSPECT (TALLYING / REPLACING)."""

from __future__ import annotations

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.interpreter import run as interpret


def _run(source: str) -> str:
    result = compile_bundle(SourceBundle(main="STRINSP.cbl", files={"STRINSP.cbl": source}))
    assert result.ok and result.program is not None, [d.model_dump() for d in result.diagnostics]
    trace = interpret(result.program)
    assert trace.outcome.status == "completed", trace.outcome
    return trace.outcome.stdout


def test_string_delimited_by_space_size_and_pointer() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. STRTEST.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 FIRST-NAME PIC X(10) VALUE "SHERLOCK".
01 LAST-NAME  PIC X(10) VALUE "HOLMES".
01 FULL-NAME  PIC X(20) VALUE SPACES.
01 PTR        PIC 99 VALUE 1.
PROCEDURE DIVISION.
    STRING FIRST-NAME DELIMITED BY SPACE
           " " DELIMITED BY SIZE
           LAST-NAME DELIMITED BY SPACE
           INTO FULL-NAME
           WITH POINTER PTR
    END-STRING.
    DISPLAY "[" FULL-NAME "]".
    DISPLAY "PTR=" PTR.
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["[SHERLOCK HOLMES     ]", "PTR=16"]


def test_inspect_tallying_all_leading_and_characters() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. INSPTAL.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 TXT      PIC X(10) VALUE "0001203000".
01 CNT-ALL  PIC 99 VALUE 0.
01 CNT-LEAD PIC 99 VALUE 0.
01 CNT-CHR  PIC 99 VALUE 0.
PROCEDURE DIVISION.
    INSPECT TXT TALLYING CNT-ALL FOR ALL "0".
    INSPECT TXT TALLYING CNT-LEAD FOR LEADING "0".
    INSPECT TXT TALLYING CNT-CHR FOR CHARACTERS.
    DISPLAY CNT-ALL "|" CNT-LEAD "|" CNT-CHR.
    STOP RUN.
"""
    )
    assert stdout.strip() == "07|03|10"


def test_inspect_replacing_all_leading_and_first() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. INSPREP.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 A PIC X(8) VALUE "00102030".
01 B PIC X(8) VALUE "00102030".
01 C PIC X(8) VALUE "00102030".
PROCEDURE DIVISION.
    INSPECT A REPLACING ALL "0" BY "X".
    INSPECT B REPLACING LEADING "0" BY " ".
    INSPECT C REPLACING FIRST "0" BY "Z".
    DISPLAY "[" A "]".
    DISPLAY "[" B "]".
    DISPLAY "[" C "]".
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["[XX1X2X3X]", "[  102030]", "[Z0102030]"]


def test_string_pointer_must_be_numeric() -> None:
    bad = compile_bundle(
        SourceBundle(
            main="BAD.cbl",
            files={
                "BAD.cbl": """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. BADPTR.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 A   PIC X(4) VALUE "HI".
01 OUT PIC X(8) VALUE SPACES.
01 PTR PIC X VALUE "1".
PROCEDURE DIVISION.
    STRING A DELIMITED BY SIZE INTO OUT WITH POINTER PTR.
    STOP RUN.
"""
            },
        )
    )
    assert not bad.ok
    assert any(d.code == "CS3015" for d in bad.diagnostics)


def test_inspect_replacing_leading_different_lengths_no_drift() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. INSPDRIFT.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 TXT PIC X(6) VALUE "AABB".
PROCEDURE DIVISION.
    INSPECT TXT REPLACING LEADING "A" BY "XY".
    DISPLAY "[" TXT "]".
    STOP RUN.
"""
    )
    assert stdout.strip() == "[XYXYBB]"


def test_string_pointer_out_of_bounds_leaves_target_and_pointer_unchanged() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. STRPTR.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 DST PIC X(6) VALUE "ABCDEF".
01 PTR PIC 99 VALUE 0.
PROCEDURE DIVISION.
    STRING "ZZ" DELIMITED BY SIZE INTO DST WITH POINTER PTR END-STRING.
    DISPLAY DST "-" PTR.
    MOVE 9 TO PTR.
    STRING "ZZ" DELIMITED BY SIZE INTO DST WITH POINTER PTR END-STRING.
    DISPLAY DST "-" PTR.
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["ABCDEF-00", "ABCDEF-09"]
