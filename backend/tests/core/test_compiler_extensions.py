"""Tests for compiler subset extensions: COMP-4, MOVE CORRESPONDING, EXIT PARAGRAPH, PERFORM VARYING AFTER."""

from __future__ import annotations

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.interpreter import run as interpret


def _run(source: str) -> tuple[str, list[str]]:
    result = compile_bundle(SourceBundle(main="TEST.cbl", files={"TEST.cbl": source}))
    assert result.ok and result.program is not None, [d.model_dump() for d in result.diagnostics]
    trace = interpret(result.program)
    assert trace.outcome.status == "completed", trace.outcome
    return trace.outcome.stdout, [d.code for d in result.diagnostics]


def test_comp4_and_computational4_behave_like_comp() -> None:
    stdout, _ = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. COMP4T.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 A PIC S9(4) COMP-4 VALUE 1234.
01 B PIC S9(4) COMPUTATIONAL-4 VALUE -56.
01 C PIC S9(4) VALUE 0.
PROCEDURE DIVISION.
    COMPUTE C = A + B.
    DISPLAY C.
    STOP RUN.
"""
    )
    assert stdout.strip() == "+1178"


def test_move_corresponding_copies_matching_leaf_fields() -> None:
    stdout, _ = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. MOVECORR.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 SRC-REC.
    05 ACCT-ID    PIC 9(4) VALUE 1234.
    05 FILLER     PIC X(2) VALUE "XX".
    05 ONLY-SRC   PIC 9(2) VALUE 99.
    05 BAL        PIC 9(5) VALUE 54321.
    05 META.
        10 CODE   PIC X(2) VALUE "AB".
01 DST-REC.
    05 ACCT-ID    PIC 9(4) VALUE 0.
    05 ONLY-DST   PIC 9(2) VALUE 77.
    05 BAL        PIC 9(5) VALUE 0.
    05 META.
        10 CODE   PIC X(2) VALUE "ZZ".
PROCEDURE DIVISION.
    MOVE CORRESPONDING SRC-REC TO DST-REC.
    DISPLAY ACCT-ID OF DST-REC "|" ONLY-DST "|" BAL OF DST-REC "|" CODE OF DST-REC.
    STOP RUN.
"""
    )
    assert stdout.strip() == "1234|77|54321|AB"


def test_move_corr_alias_and_non_group_error() -> None:
    bad = compile_bundle(
        SourceBundle(
            main="BAD.cbl",
            files={
                "BAD.cbl": """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. BADCORR.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 A PIC 9(4) VALUE 1.
01 B PIC 9(4) VALUE 2.
PROCEDURE DIVISION.
    MOVE CORR A TO B.
    STOP RUN.
"""
            },
        )
    )
    assert not bad.ok
    assert any(d.code == "CS3016" for d in bad.diagnostics)


def test_exit_paragraph_skips_remaining_statements() -> None:
    stdout, _ = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. EXITPARA.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 FLAG PIC 9 VALUE 1.
PROCEDURE DIVISION.
MAIN-PARA.
    PERFORM WORK-PARA.
    DISPLAY "DONE".
    STOP RUN.
WORK-PARA.
    DISPLAY "START".
    IF FLAG = 1
        EXIT PARAGRAPH
    END-IF.
    DISPLAY "SKIPPED".
"""
    )
    assert stdout.splitlines() == ["START", "DONE"]


def test_perform_varying_after_nested_loops() -> None:
    stdout, _ = _run(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. VARYAFT.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 I     PIC 9 VALUE 0.
01 J     PIC 9 VALUE 0.
01 TOTAL PIC 9(3) VALUE 0.
PROCEDURE DIVISION.
    PERFORM VARYING I FROM 1 BY 1 UNTIL I > 2
            AFTER   J FROM 1 BY 1 UNTIL J > 3
        COMPUTE TOTAL = TOTAL + (I * 10 + J)
        DISPLAY I "," J
    END-PERFORM.
    DISPLAY "T=" TOTAL.
    STOP RUN.
"""
    )
    assert stdout.splitlines() == ["1,1", "1,2", "1,3", "2,1", "2,2", "2,3", "T=102"]


def test_perform_varying_after_rejects_non_numeric_counter() -> None:
    bad = compile_bundle(
        SourceBundle(
            main="BAD.cbl",
            files={
                "BAD.cbl": """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. BADVARY.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 I PIC 9 VALUE 0.
01 J PIC X VALUE "A".
PROCEDURE DIVISION.
    PERFORM VARYING I FROM 1 BY 1 UNTIL I > 2
            AFTER   J FROM 1 BY 1 UNTIL J > 2
        CONTINUE
    END-PERFORM.
    STOP RUN.
"""
            },
        )
    )
    assert not bad.ok
    assert any(d.code == "CS3015" for d in bad.diagnostics)
