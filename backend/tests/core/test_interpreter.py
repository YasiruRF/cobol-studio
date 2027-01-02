"""Instruction interpreter and trace coverage (C-07).

Expected stdout in these tests was produced by GnuCOBOL (cobolstudio/gnucobol image).
"""

from datetime import datetime
from pathlib import Path

import pytest

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.trace import Trace
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.interpreter import run
from cobolstudio.core.layout import MAX_STORAGE_BYTES


def _compile(source: str):
    result = compile_bundle(SourceBundle(files={"P.cbl": source}, main="P.cbl"))
    assert result.ok, result.diagnostics
    assert result.program is not None
    return result.program


def test_perform_call_computes_and_records_byte_changes() -> None:
    program = _compile(
        """       IDENTIFICATION DIVISION.
       PROGRAM-ID. P.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 AMOUNT PIC S9(3)V99 COMP-3 VALUE 0.
       PROCEDURE DIVISION.
       MAIN.
           PERFORM ADD-AMOUNT
           DISPLAY AMOUNT
           STOP RUN.
       ADD-AMOUNT.
           COMPUTE AMOUNT ROUNDED = 1.235.
"""
    )

    trace = run(program)

    assert trace.outcome.status == "completed"
    assert trace.outcome.stdout == "+001.24\n"
    Trace.model_validate_json(trace.model_dump_json())
    change = next(change for event in trace.events for change in event.changes)
    assert change.name == "AMOUNT"
    assert change.before_hex != change.after_hex
    assert change.after_value == "1.24"
    assert any(event.call_depth == 1 for event in trace.events)


def test_step_limit_stops_an_unbounded_loop_with_a_valid_trace() -> None:
    program = _compile(
        """       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOOP.
       PROCEDURE DIVISION.
       MAIN.
           PERFORM UNTIL 1 = 0
               CONTINUE
           END-PERFORM
           STOP RUN.
"""
    )

    trace = run(program, step_limit=12)

    assert trace.outcome.status == "step_limit"
    assert trace.outcome.steps == 12
    assert trace.outcome.error is not None
    assert trace.outcome.error.code == "CS4001"
    Trace.model_validate_json(trace.model_dump_json())


def test_on_size_error_branches_without_changing_the_receiver() -> None:
    program = _compile(
        """       IDENTIFICATION DIVISION.
       PROGRAM-ID. SIZEERR.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 SMALL PIC 99 VALUE 7.
       PROCEDURE DIVISION.
       MAIN.
           COMPUTE SMALL = 123
               ON SIZE ERROR DISPLAY 'E'
               NOT ON SIZE ERROR DISPLAY 'K'
           END-COMPUTE
           DISPLAY SMALL
           STOP RUN.
"""
    )

    trace = run(program)

    assert trace.outcome.status == "completed"
    assert trace.outcome.stdout == "E\n07\n"
    assert any(event.op == "BRANCH" and event.size_error for event in trace.events)


def _program(data: str, procedure: str) -> str:
    def indent(block: str) -> str:
        return "".join(f"       {line}\n" for line in block.strip("\n").splitlines())

    return (
        indent("IDENTIFICATION DIVISION.\nPROGRAM-ID. T.\nDATA DIVISION.\nWORKING-STORAGE SECTION.")
        + indent(data)
        + indent("PROCEDURE DIVISION.\nMAIN.")
        + indent(procedure)
        + indent("    STOP RUN.")
    )


def _stdout(data: str, procedure: str) -> str:
    trace = run(_compile(_program(data, procedure)))
    assert trace.outcome.status == "completed", trace.outcome
    Trace.model_validate_json(trace.model_dump_json())
    return trace.outcome.stdout


@pytest.mark.parametrize(
    ("data", "procedure", "expected"),
    [
        pytest.param("01 A PIC 999.", "    MOVE 12345 TO A\n    DISPLAY A", "345\n", id="move-truncates"),
        pytest.param("01 A PIC 999.", "    COMPUTE A = 1234\n    DISPLAY A", "234\n", id="compute-truncates"),
        pytest.param("01 A PIC 999 VALUE 5.", "    ADD 999 TO A\n    DISPLAY A", "004\n", id="add-truncates"),
        pytest.param(
            "01 A PIC 999 VALUE 5.",
            "    COMPUTE A = 1234 ON SIZE ERROR DISPLAY 'SE' END-COMPUTE\n    DISPLAY A",
            "SE\n005\n",
            id="size-error-clause-keeps-receiver",
        ),
    ],
)
def test_overflow_truncates_unless_on_size_error_is_coded(data: str, procedure: str, expected: str) -> None:
    assert _stdout(data, procedure) == expected


def test_divide_by_zero_is_a_size_error_not_a_crash() -> None:
    data = "01 A PIC 999 VALUE 5.\n01 B PIC 9 VALUE 0."
    procedure = (
        "    DIVIDE B INTO A\n    DISPLAY A\n    COMPUTE A = 10 / B\n    DISPLAY A\n"
        "    DIVIDE B INTO A ON SIZE ERROR DISPLAY 'SE' END-DIVIDE\n    DISPLAY A"
    )
    assert _stdout(data, procedure) == "005\n005\nSE\n005\n"


def test_remainder_uses_the_stored_quotient() -> None:
    data = "01 Q PIC 9V9.\n01 R PIC 9V9.\n01 Q2 PIC 99.\n01 R2 PIC 9."
    procedure = (
        "    DIVIDE 7 BY 2 GIVING Q REMAINDER R\n    DISPLAY Q ' ' R\n"
        "    DIVIDE 99 BY 7 GIVING Q2 REMAINDER R2\n    DISPLAY Q2 ' ' R2"
    )
    assert _stdout(data, procedure) == "3.5 0.0\n14 1\n"


def test_display_keeps_pic_width_and_sign() -> None:
    data = (
        "01 D3 PIC 9(3) VALUE 5.\n01 S3 PIC S9(3) VALUE -5.\n01 SV PIC S9(3)V99 VALUE 12.5.\n"
        "01 UV PIC 9(3)V99 VALUE 12.5.\n01 C3 PIC S9(3)V99 COMP-3 VALUE 1.24.\n01 CB PIC S9(4) COMP VALUE -7."
    )
    procedure = "    DISPLAY D3 ' ' S3 ' ' SV ' ' UV ' ' C3 ' ' CB"
    assert _stdout(data, procedure) == "005 -005 +012.50 012.50 +001.24 -0007\n"


def test_redefines_and_occurs_initialisation() -> None:
    data = '01 RA PIC X(4) VALUE "ABCD".\n01 RB REDEFINES RA PIC 9(4).\n01 TB.\n   05 N PIC 9(2) OCCURS 3.'
    procedure = "    DISPLAY RA\n    ADD 1 TO N(2)\n    DISPLAY N(1) N(2) N(3)"
    assert _stdout(data, procedure) == "ABCD\n000100\n"


def test_occurs_changes_appear_in_the_trace() -> None:
    trace = run(_compile(_program("01 TB.\n   05 N PIC 9(2) OCCURS 3.", "    ADD 1 TO N(2)")))
    names = [change.name for event in trace.events for change in event.changes]
    assert names == ["N(2)"]


def test_88_level_on_a_short_text_value() -> None:
    data = '01 F PIC X(5) VALUE "ABC".\n   88 OK VALUE "ABC".'
    assert _stdout(data, "    IF OK DISPLAY 'T' ELSE DISPLAY 'F' END-IF") == "T\n"


def test_class_tests_check_raw_bytes() -> None:
    data = '01 G PIC X(4) VALUE "12  ".\n01 H PIC X(5) VALUE "AB CD".\n01 BAD PIC 9(2).'
    procedure = (
        "    IF G NUMERIC DISPLAY 'T' ELSE DISPLAY 'F' END-IF\n"
        "    IF H ALPHABETIC DISPLAY 'T' ELSE DISPLAY 'F' END-IF\n"
        "    MOVE 'AB' TO BAD(1:2)\n"
        "    IF BAD NUMERIC DISPLAY 'T' ELSE DISPLAY 'F' END-IF"
    )
    assert _stdout(data, procedure) == "F\nT\nF\n"


def test_figurative_constants_fill_the_receiver() -> None:
    data = "01 FZ PIC X(4)."
    procedure = (
        "    MOVE ZEROS TO FZ\n    DISPLAY '[' FZ ']'\n    MOVE HIGH-VALUES TO FZ\n"
        "    IF FZ = HIGH-VALUES DISPLAY 'T' ELSE DISPLAY 'F' END-IF"
    )
    assert _stdout(data, procedure) == "[0000]\nT\n"


def test_reference_modification_reads_stored_bytes() -> None:
    data = '01 NN PIC 9(4) VALUE 42.\n01 GR.\n   05 G1 PIC X(2) VALUE "PQ".\n   05 G2 PIC X(2) VALUE "RS".'
    assert _stdout(data, "    DISPLAY NN(1:2) ' ' GR(2:2)") == "00 QR\n"


def test_size_error_flag_is_only_on_the_failing_step() -> None:
    trace = run(_compile(_program("01 A PIC 9.", "    COMPUTE A = 10\n    MOVE 1 TO A\n    DISPLAY A")))
    flagged = [event.op for event in trace.events if event.size_error]
    assert flagged == ["COMPUTE"]


_LOANCALC = (Path(__file__).parents[3] / "samples" / "loancalc" / "LOANCALC.cbl").read_text()


@pytest.mark.parametrize(
    ("record_hex", "expected_hex"),
    [
        pytest.param("000123456c" + b"01250045".hex(), "000015432c000002469c0141357c", id="late"),
        pytest.param("099999999c" + b"05000031".hex(), "050000000c002000000c1999999c", id="overflow"),
    ],
)
def test_loancalc_matches_gnucobol_and_traces_comp3_bytes(record_hex: str, expected_hex: str) -> None:
    record = bytes.fromhex(record_hex).decode("latin-1")

    trace = run(_compile(_LOANCALC), stdin=[record])

    assert trace.outcome.status == "completed", trace.outcome
    assert trace.outcome.stdout.encode("latin-1").hex() == expected_hex
    Trace.model_validate_json(trace.model_dump_json())
    change = next(c for event in trace.events for c in event.changes if c.name == "NEW-BALANCE")
    assert change.after_hex == expected_hex[-8:]


def test_accept_preserves_trailing_cr_byte_in_comp3_record() -> None:
    # Last field is negative COMP-3 ending in digit 0 -> final byte 0x0d ('\r').
    program = _compile(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. CRREC.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 REC.
    05 BAL PIC S9(3)V99 COMP-3.
PROCEDURE DIVISION.
    ACCEPT REC.
    DISPLAY BAL.
    STOP RUN.
"""
    )
    record = bytes.fromhex("00100d").decode("latin-1")
    trace = run(program, stdin=[record])
    assert trace.outcome.status == "completed", trace.outcome
    bal_change = next(c for e in trace.events for c in e.changes if c.name == "BAL")
    assert bal_change.after_hex == "00100d"


def test_decimal_overflow_reports_size_error_instead_of_crashing() -> None:
    program = _compile(
        """\
>>SOURCE FORMAT FREE
IDENTIFICATION DIVISION.
PROGRAM-ID. OVFL.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 X PIC 9(4) VALUE 0.
PROCEDURE DIVISION.
    COMPUTE X = 9 ** 2000000
        ON SIZE ERROR DISPLAY "SIZE"
    END-COMPUTE.
    STOP RUN.
"""
    )
    trace = run(program)
    assert trace.outcome.status == "completed", trace.outcome
    assert "SIZE" in trace.outcome.stdout


def test_para_end_event_names_the_paragraph_that_ended() -> None:
    program = _compile(
        """       IDENTIFICATION DIVISION.
       PROGRAM-ID. P.
       PROCEDURE DIVISION.
       MAIN.
           PERFORM SUB
           STOP RUN.
       SUB.
           DISPLAY 'S'.
"""
    )

    trace = run(program)

    para_end = next(event for event in trace.events if event.op == "PARA_END")
    assert (para_end.para, para_end.block) == ("SUB", "SUB.b0")


def test_accept_date_uses_a_fixed_clock() -> None:
    data = "01 D PIC 9(6).\n01 T PIC 9(6)."
    procedure = "    ACCEPT D FROM DATE\n    ACCEPT T FROM TIME\n    DISPLAY D ' ' T"
    assert _stdout(data, procedure) == "260101 000000\n"
    trace = run(_compile(_program(data, procedure)), now=datetime(2026, 12, 10, 23, 59, 1))
    assert trace.outcome.stdout == "261210 235901\n"


def test_all_string_literal_repeats_to_fill_receiver() -> None:
    # Expected output recorded from GnuCOBOL (issue #45).
    data = '01 F PIC X(4).\n01 G PIC X(5) VALUE ALL "XY".'
    procedure = """    MOVE ALL "AB" TO F DISPLAY "[" F "]"
    DISPLAY "[" G "]"
    MOVE ALL "AB" TO G DISPLAY "[" G "]"
    IF F = ALL "AB" DISPLAY "EQ" ELSE DISPLAY "NE" END-IF
    IF G = ALL "AB" DISPLAY "EQ" ELSE DISPLAY "NE" END-IF
    IF G = ALL "AC" DISPLAY "EQ" ELSE DISPLAY "NE" END-IF"""
    assert _stdout(data, procedure) == "[ABAB]\n[XYXYX]\n[ABABA]\nEQ\nEQ\nNE\n"


def test_move_numeric_to_alphanumeric_keeps_unsigned_digits() -> None:
    # Expected output recorded from GnuCOBOL (issue #46).
    data = """01 N PIC 9(3) VALUE 5.
01 S PIC S9(3) VALUE -42.
01 P PIC S9(3) COMP-3 VALUE -7.
01 X PIC X(6).
01 Y PIC X(2)."""
    procedure = """    MOVE N TO X DISPLAY "[" X "]"
    MOVE S TO X DISPLAY "[" X "]"
    MOVE P TO X DISPLAY "[" X "]"
    MOVE N TO Y DISPLAY "[" Y "]"
    MOVE 12 TO X DISPLAY "[" X "]"
    MOVE -3 TO X DISPLAY "[" X "]\""""
    assert _stdout(data, procedure) == "[005   ]\n[042   ]\n[007   ]\n[00]\n[12    ]\n[3     ]\n"


def test_evaluate_when_not_binds_tighter_than_and_or() -> None:
    # GnuCOBOL prints OR-Y / AND-N (issue #29).
    procedure = """    EVALUATE TRUE
        WHEN NOT A = 1 OR B = 2 DISPLAY "OR-Y"
        WHEN OTHER DISPLAY "OR-N"
    END-EVALUATE
    EVALUATE TRUE
        WHEN NOT A = 1 AND B = 3 DISPLAY "AND-Y"
        WHEN OTHER DISPLAY "AND-N"
    END-EVALUATE"""
    assert _stdout("01 A PIC 9 VALUE 1.\n01 B PIC 9 VALUE 2.", procedure) == "OR-Y\nAND-N\n"


def test_storage_size_limit_returns_runtime_error_without_allocating() -> None:
    program = _compile(
        """       IDENTIFICATION DIVISION.
       PROGRAM-ID. BIG.
       PROCEDURE DIVISION.
       MAIN.
           STOP RUN.
"""
    )
    oversized = program.model_copy(update={"storage_size": MAX_STORAGE_BYTES + 1})

    trace = run(oversized)

    assert trace.outcome.status == "runtime_error"
    assert trace.outcome.error is not None
    assert trace.outcome.error.code == "CS7002"
    assert trace.outcome.steps == 0
    Trace.model_validate_json(trace.model_dump_json())


def test_lowered_storage_with_perform_times_counter_fails_compile() -> None:
    source = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. BIGLOOP.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 BIG PIC X(65535) OCCURS 16.
       01 TAIL PIC X(16).
       PROCEDURE DIVISION.
       MAIN.
           PERFORM 1 TIMES
               CONTINUE
           END-PERFORM
           STOP RUN.
"""
    result = compile_bundle(SourceBundle(files={"BIGLOOP.cbl": source}, main="BIGLOOP.cbl"))

    assert not result.ok
    assert result.program is None
    assert any(d.code == "CS9001" and str(MAX_STORAGE_BYTES) in d.message for d in result.diagnostics)
