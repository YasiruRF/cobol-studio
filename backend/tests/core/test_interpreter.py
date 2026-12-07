"""Instruction interpreter and trace coverage (C-07)."""

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.trace import Trace
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.interpreter import run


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
    assert trace.outcome.stdout == "1.24\n"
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
    assert trace.outcome.stdout == "E\n7\n"
    assert any(event.op == "BRANCH" and event.size_error for event in trace.events)
