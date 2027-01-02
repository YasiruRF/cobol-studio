"""Tests for UNSTRING (DELIMITED BY [ALL] ... [OR ...], WITH POINTER, TALLYING IN)."""

from __future__ import annotations

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.interpreter import run as interpret


def _run(source: str) -> str:
    result = compile_bundle(SourceBundle(main="UNSTR.cbl", files={"UNSTR.cbl": source}))
    assert result.ok and result.program is not None, [d.model_dump() for d in result.diagnostics]
    trace = interpret(result.program)
    assert trace.outcome.status == "completed", trace.outcome
    return trace.outcome.stdout


def test_unstring_empty_token_into_numeric_and_following_verb() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. UNSTR3.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC PIC X(10) VALUE "12,,34".
01 N1  PIC 9(4) VALUE 99.
01 N2  PIC 9(4) VALUE 99.
01 N3  PIC 9(4) VALUE 99.
01 OUT PIC X(6) VALUE SPACES.
PROCEDURE DIVISION.
    IF N1 = 99
        UNSTRING SRC DELIMITED BY "," INTO N1 N2 N3
        STRING "OK" DELIMITED BY SIZE INTO OUT
    END-IF.
    DISPLAY N1 "-" N2 "-" N3 "-" OUT.
    STOP RUN.
"""
    )
    assert stdout.strip() == "0012-0000-0034-OK"


def test_unstring_count_in_is_reported_as_unsupported() -> None:
    source = """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. UNSTRCNT.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC PIC X(5) VALUE "AA,BB".
01 A   PIC X(4).
01 C   PIC 99.
PROCEDURE DIVISION.
    UNSTRING SRC DELIMITED BY "," INTO A COUNT IN C END-UNSTRING.
    STOP RUN.
"""
    bad = compile_bundle(SourceBundle(main="BAD.cbl", files={"BAD.cbl": source}))
    assert [d.code for d in bad.diagnostics] == ["CS9001"]


def test_unstring_comma_delimited_with_tallying_and_pointer() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. UNSTR1.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC PIC X(20) VALUE "ALICE,BOB,CAROL".
01 F1  PIC X(8) VALUE SPACES.
01 F2  PIC X(8) VALUE SPACES.
01 F3  PIC X(8) VALUE SPACES.
01 PTR PIC 99 VALUE 1.
01 CNT PIC 99 VALUE 0.
PROCEDURE DIVISION.
    UNSTRING SRC DELIMITED BY ","
        INTO F1 F2 F3
        WITH POINTER PTR
        TALLYING IN CNT
    END-UNSTRING.
    DISPLAY "[" F1 "][" F2 "][" F3 "]".
    DISPLAY "CNT=" CNT " PTR=" PTR.
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["[ALICE   ][BOB     ][CAROL   ]", "CNT=03 PTR=21"]


def test_unstring_all_spaces_and_or_delimiter() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. UNSTR2.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC PIC X(20) VALUE "ONE   TWO;THREE".
01 A   PIC X(6) VALUE SPACES.
01 B   PIC X(6) VALUE SPACES.
01 C   PIC X(6) VALUE SPACES.
PROCEDURE DIVISION.
    UNSTRING SRC DELIMITED BY ALL SPACE OR ";"
        INTO A B C
    END-UNSTRING.
    DISPLAY "[" A "][" B "][" C "]".
    STOP RUN.
"""
    )
    assert stdout.strip() == "[ONE   ][TWO   ][THREE ]"


def test_unstring_rejects_non_numeric_pointer_and_tally() -> None:
    bad = compile_bundle(
        SourceBundle(
            main="BAD.cbl",
            files={
                "BAD.cbl": """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. BADUNSTR.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC PIC X(10) VALUE "A,B".
01 F1  PIC X(4) VALUE SPACES.
01 F2  PIC X(4) VALUE SPACES.
01 PTR PIC X VALUE "1".
01 CNT PIC X VALUE "0".
PROCEDURE DIVISION.
    UNSTRING SRC DELIMITED BY "," INTO F1 F2 WITH POINTER PTR TALLYING IN CNT.
    STOP RUN.
"""
            },
        )
    )
    assert not bad.ok
    assert sum(1 for d in bad.diagnostics if d.code == "CS3015") == 2


def test_unstring_tallying_before_pointer_and_pointer_overflow() -> None:
    stdout = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. UNSTRPTR.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC PIC X(10) VALUE "AA,BB".
01 F1  PIC X(4) VALUE "KEEP".
01 F2  PIC X(4) VALUE "SAME".
01 PTR PIC 99 VALUE 1.
01 CNT PIC 99 VALUE 0.
PROCEDURE DIVISION.
    UNSTRING SRC DELIMITED BY ","
        INTO F1 F2
        TALLYING IN CNT
        WITH POINTER PTR
    END-UNSTRING.
    DISPLAY F1 "-" F2 "-" CNT "-" PTR.
    MOVE 0 TO PTR.
    UNSTRING SRC DELIMITED BY ","
        INTO F1 F2
        WITH POINTER PTR
        TALLYING IN CNT
    END-UNSTRING.
    DISPLAY F1 "-" F2 "-" CNT "-" PTR.
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["AA  -BB  -02-11", "AA  -BB  -02-00"]
