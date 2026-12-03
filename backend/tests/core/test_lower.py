"""Tests for IR lowering and the compiler entry point (C-06).

Control flow is checked by running the IR through ``_walk``, a tiny
test-only executor (plain Decimal values, no byte encoding: that is C-07),
and comparing its DISPLAY output with GnuCOBOL 3.1.2 output for the same
source (recorded below; the programs only DISPLAY literals or integers).
"""

import operator
from collections.abc import Callable, Iterator
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Any

import pytest

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.ir import (
    BinOp,
    Branch,
    ClassTest,
    Cmp,
    CompileResult,
    Compute,
    CondName,
    Display,
    Expr,
    Jump,
    LitExpr,
    Logic,
    Move,
    Neg,
    Not,
    NumLit,
    ParaEnd,
    PerformCall,
    Program,
    Ref,
    SetTrue,
    SizeError,
    Stop,
    StrLit,
)
from cobolstudio.core.compiler import compile_bundle

SAMPLES = Path(__file__).resolve().parents[3] / "samples"
HEAD = "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. T.\n       PROCEDURE DIVISION.\n"

# Exercises DIVIDE GIVING/REMAINDER/INTO, SUBTRACT GIVING, MULTIPLY, ADD TO,
# 88-levels and SET, EVALUATE (TRUE, ALSO, THRU, NOT, ANY, stacked WHEN,
# OTHER), PERFORM VARYING / TIMES / THRU / section / UNTIL, nested IF with a
# period-closed ELSE, and fall-through between paragraphs and sections.
FLOW = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. FLOW.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 A PIC 9(5) VALUE 7.
       01 B PIC 9(5) VALUE 2.
       01 Q PIC 9(5).
       01 R PIC 9(5).
       01 I PIC 9(5).
       01 N PIC 9(5) VALUE 0.
       01 S PIC X VALUE "N".
          88 S-YES VALUE "Y".
          88 S-NO VALUE "N".
       PROCEDURE DIVISION.
           DISPLAY "START"
           DIVIDE A BY B GIVING Q REMAINDER R
           IF Q = 3 AND R = 1 DISPLAY "DIV-REM OK" END-IF
           DIVIDE B INTO A GIVING Q
           IF Q = 3 DISPLAY "DIV-INTO OK" ELSE DISPLAY "DIV-INTO BAD"
           END-IF
           SUBTRACT B FROM A GIVING Q
           MULTIPLY 2 BY Q
           IF Q = 10 DISPLAY "SUB-MUL OK" END-IF
           ADD A B TO Q N
           IF Q = 19 AND N = 9 DISPLAY "ADD-TO OK" END-IF
           IF S-YES DISPLAY "BAD" ELSE DISPLAY "S-NO" END-IF
           SET S-YES TO TRUE
           IF S-YES AND NOT S-NO DISPLAY "SET OK" END-IF
           PERFORM VARYING I FROM 1 BY 1 UNTIL I > 4
               EVALUATE TRUE
                   WHEN I = 1 DISPLAY "E-ONE"
                   WHEN I = 2
                   WHEN I = 3 DISPLAY "E-TWO-THREE"
                   WHEN OTHER DISPLAY "E-OTHER"
               END-EVALUATE
               EVALUATE I ALSO S
                   WHEN 1 THRU 2 ALSO "Y" DISPLAY "V-LOW-Y"
                   WHEN NOT 4 ALSO ANY DISPLAY "V-NOT4"
                   WHEN ANY ALSO "N" DISPLAY "V-N"
                   WHEN OTHER DISPLAY "V-OTHER"
               END-EVALUATE
           END-PERFORM
           MOVE 0 TO N
           PERFORM P1 3 TIMES
           IF N = 3 DISPLAY "TIMES OK" END-IF
           PERFORM P1 THRU P2
           PERFORM SEC-B
           PERFORM P1 UNTIL N > 6
           DISPLAY "N-LOOP DONE"
           IF A > 5
               IF B > 5 DISPLAY "BAD" ELSE DISPLAY "NESTED-ELSE"
           ELSE
               DISPLAY "BAD".
           DISPLAY "FALL INTO P1".
       P1.
           ADD 1 TO N
           DISPLAY "IN-P1".
       P2.
           DISPLAY "IN-P2".
       SEC-B SECTION.
       P3.
           DISPLAY "IN-P3".
       P4.
           DISPLAY "IN-P4".
       SEC-END SECTION.
       P5.
           DISPLAY "END"
           STOP RUN.
"""

FLOW_GNUCOBOL_OUTPUT = [
    "START",
    "DIV-REM OK",
    "DIV-INTO OK",
    "SUB-MUL OK",
    "ADD-TO OK",
    "S-NO",
    "SET OK",
    "E-ONE",
    "V-LOW-Y",
    "E-TWO-THREE",
    "V-LOW-Y",
    "E-TWO-THREE",
    "V-NOT4",
    "E-OTHER",
    "V-OTHER",
    "IN-P1",
    "IN-P1",
    "IN-P1",
    "TIMES OK",
    "IN-P1",
    "IN-P2",
    "IN-P3",
    "IN-P4",
    "IN-P1",
    "IN-P1",
    "IN-P1",
    "N-LOOP DONE",
    "NESTED-ELSE",
    "FALL INTO P1",
    "IN-P1",
    "IN-P2",
    "IN-P3",
    "IN-P4",
    "END",
]

# GnuCOBOL 3.1.2 loop semantics: TIMES count read once; negative count runs
# zero times; VARYING set/test/body/increment; WITH TEST AFTER tests before
# incrementing; changing the VARYING variable in the body takes effect.
LOOPS = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. LP.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 N PIC S9(3) VALUE 3.
       01 I PIC S9(3).
       01 C PIC 9(3) VALUE 0.
       PROCEDURE DIVISION.
           PERFORM N TIMES
               ADD 1 TO C
               MOVE 1 TO N
           END-PERFORM
           DISPLAY "TIMES-ONCE " C
           MOVE -2 TO N
           MOVE 0 TO C
           PERFORM N TIMES ADD 1 TO C END-PERFORM
           DISPLAY "NEG-TIMES " C
           PERFORM VARYING I FROM 1 BY 1 UNTIL I > 3
               DISPLAY "V " I
           END-PERFORM
           DISPLAY "AFTER-V " I
           PERFORM WITH TEST AFTER VARYING I FROM 5 BY 1 UNTIL I > 3
               DISPLAY "TA " I
           END-PERFORM
           DISPLAY "AFTER-TA " I
           MOVE 9 TO I
           PERFORM UNTIL I > 3 DISPLAY "NEVER" END-PERFORM
           PERFORM WITH TEST AFTER UNTIL I > 3
               DISPLAY "ONCE"
           END-PERFORM
           PERFORM VARYING I FROM 1 BY 2 UNTIL I > 4
               ADD 1 TO I
               DISPLAY "VM " I
           END-PERFORM
           STOP RUN.
"""

LOOPS_GNUCOBOL_OUTPUT = [
    "TIMES-ONCE 3",
    "NEG-TIMES 0",
    "V 1",
    "V 2",
    "V 3",
    "AFTER-V 4",
    "TA 5",
    "AFTER-TA 5",
    "ONCE",
    "VM 2",
    "VM 5",
]


def _compile(source: str) -> CompileResult:
    result = compile_bundle(SourceBundle(files={"P.cbl": source}, main="P.cbl"))
    CompileResult.model_validate_json(result.model_dump_json())  # JSON round-trip is valid
    return result


def _program(source: str) -> Program:
    result = _compile(source)
    assert result.ok, result.diagnostics
    assert result.program is not None
    return result.program


def _code(*procedure: str, data: tuple[str, ...] = ()) -> Program:
    lines = [
        "IDENTIFICATION DIVISION.",
        "PROGRAM-ID. T.",
        "DATA DIVISION.",
        "WORKING-STORAGE SECTION.",
        "01 N PIC 9(3).",
        *data,
        "PROCEDURE DIVISION.",
        *procedure,
    ]
    return _program("".join(f"       {line}\n" for line in lines))


# ---------------------------------------------------------------- test-only executor


class _Stop(Exception):
    pass


_COMPARE: dict[str, Callable[[Any, Any], bool]] = {
    "=": operator.eq,
    "<>": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def _literal(lit: object) -> Decimal | str:
    if isinstance(lit, NumLit):
        return Decimal(lit.value)
    if isinstance(lit, StrLit):
        return lit.value
    return Decimal(0)  # figurative constants: ZERO is all the tests need


def _walk(program: Program, step_limit: int = 10_000) -> list[str]:
    """Run IR control flow with plain Decimal values; return DISPLAY lines."""
    fields = {f.id: f for f in program.fields}
    conditions = {c.id: c for c in program.conditions}
    values: dict[str, Decimal | str] = {}
    for f in program.fields:
        lit = f.value
        values[f.id] = (
            Decimal(lit.value)
            if isinstance(lit, NumLit)
            else lit.value
            if isinstance(lit, StrLit)
            else Decimal(0)
        )
    paragraphs = {p.name: p for p in program.paragraphs}
    output: list[str] = []
    steps = iter(range(step_limit))

    def store(ref: Ref, value: Decimal | str, rounded: bool = False) -> None:
        pic = fields[ref.field].pic
        if isinstance(value, Decimal) and pic is not None and pic.category == "NUMERIC":
            exp = Decimal(1).scaleb(-pic.scale)
            value = value.quantize(exp, rounding="ROUND_HALF_UP" if rounded else ROUND_DOWN)
        values[ref.field] = value

    def ev(expr: Expr) -> Decimal | str:
        if isinstance(expr, Ref):
            return values[expr.field]
        if isinstance(expr, LitExpr):
            lit = expr.value
            return (
                Decimal(lit.value)
                if isinstance(lit, NumLit)
                else Decimal(0)
                if lit.value == "ZERO"
                else lit.value
            )
        if isinstance(expr, Neg):
            return -Decimal(ev(expr.operand))
        assert isinstance(expr, BinOp)
        left, right = Decimal(ev(expr.left)), Decimal(ev(expr.right))
        return {
            "+": left + right,
            "-": left - right,
            "*": left * right,
            "/": left / right,
            "**": left**right,
        }[expr.op]

    def test(cond: object) -> bool:
        if isinstance(cond, Cmp):
            left, right = ev(cond.left), ev(cond.right)
            return _COMPARE[cond.op](left, right)
        if isinstance(cond, CondName):
            c = conditions[cond.condition]
            return any(values[c.field] == v.value for v in c.values)
        if isinstance(cond, Logic):
            results = (test(o) for o in cond.operands)
            return all(results) if cond.kind == "and" else any(results)
        if isinstance(cond, Not):
            return not test(cond.operand)
        assert isinstance(cond, (SizeError, ClassTest))
        return False

    def show(value: Decimal | str) -> str:
        return str(int(value)) if isinstance(value, Decimal) else value

    def run(name: str, thru: str | None) -> Iterator[None]:
        """Execute from paragraph ``name``; return after ``thru`` (None: to the end)."""
        para = paragraphs[name]
        while True:
            blocks = {b.id: b for b in para.blocks}
            block = blocks[para.entry_block]
            while True:
                next(steps)
                for instr in block.instrs:
                    if isinstance(instr, Move):
                        for t in instr.targets:
                            store(t, ev(instr.source))
                    elif isinstance(instr, Compute):
                        value = Decimal(ev(instr.expr))
                        for t in instr.targets:
                            current = Decimal(values[t.ref.field])
                            new = {
                                "COMPUTE": value,
                                "ADD": current + value,
                                "SUBTRACT": current - value,
                                "MULTIPLY": current * value,
                                "DIVIDE": value if instr.remainder else current / value,
                            }[instr.verb]
                            store(t.ref, new, t.rounded)
                        if instr.remainder is not None:
                            assert isinstance(instr.expr, BinOp)
                            dividend, divisor = Decimal(ev(instr.expr.left)), Decimal(ev(instr.expr.right))
                            quotient = Decimal(values[instr.targets[0].ref.field])
                            store(instr.remainder, dividend - quotient * divisor)
                    elif isinstance(instr, Display):
                        output.append("".join(show(ev(i)) for i in instr.items))
                    elif isinstance(instr, SetTrue):
                        c = conditions[instr.condition]
                        values[c.field] = _literal(c.values[0])
                    elif isinstance(instr, PerformCall):
                        yield from run(instr.para, instr.thru or instr.para)
                term = block.terminator
                if isinstance(term, Jump):
                    block = blocks[term.target]
                elif isinstance(term, Branch):
                    block = blocks[term.if_true if test(term.cond) else term.if_false]
                elif isinstance(term, Stop):
                    raise _Stop
                else:
                    assert isinstance(term, ParaEnd)
                    break
            if para.name == thru or term.next_para is None:
                return
            para = paragraphs[term.next_para]

    try:
        for _ in run(program.entry_paragraph, None):
            pass
    except _Stop:
        pass
    return output


# ---------------------------------------------------------------- behaviour vs GnuCOBOL


def test_control_flow_matches_gnucobol():
    assert _walk(_program(FLOW)) == FLOW_GNUCOBOL_OUTPUT


def test_loop_semantics_match_gnucobol():
    output = [" ".join(line.split()) for line in _walk(_program(LOOPS))]
    assert output == LOOPS_GNUCOBOL_OUTPUT


# ---------------------------------------------------------------- structure


def test_hello_compiles_to_valid_ir():
    program = _program((SAMPLES / "hello" / "HELLO.cbl").read_text())
    assert (program.program_id, program.entry_paragraph) == ("HELLO", "MAIN-PARA")
    assert program.source_files == ["P.cbl"]
    (para,) = program.paragraphs
    header = para.blocks[1]
    assert isinstance(header.terminator, Branch)
    # Hidden TIMES counter after WS-COUNT: PIC S9(9) COMP, 4 bytes.
    counter = program.fields[-1]
    assert (counter.name, counter.level, counter.offset, counter.length, counter.usage) == (
        "$TIMES-1",
        77,
        2,
        4,
        "COMP",
    )
    assert program.storage_size == 6
    assert _walk(program) == ["HELLO FROM COBOL STUDIO 3"]


def test_every_instruction_and_branch_has_a_source_location():
    program = _program(FLOW)
    for para in program.paragraphs:
        for block in para.blocks:
            for instr in block.instrs:
                assert instr.src.line >= 1
            if isinstance(block.terminator, Branch):
                assert block.terminator.src is not None


def test_arithmetic_verb_conventions():
    add, giving, divide = (
        _code(
            "ADD 1 2 TO N.",
            "ADD 1 TO N GIVING N ROUNDED.",
            "DIVIDE 7 BY 2 GIVING N REMAINDER R.",
            data=("01 R PIC 9.",),
        )
        .paragraphs[0]
        .blocks[0]
        .instrs
    )
    assert isinstance(add, Compute) and add.verb == "ADD"
    assert isinstance(add.expr, BinOp) and add.expr.op == "+"
    assert isinstance(giving, Compute) and giving.verb == "COMPUTE" and giving.targets[0].rounded
    assert isinstance(divide, Compute) and divide.verb == "DIVIDE" and divide.remainder is not None


def test_size_error_branches_to_handlers_and_joins():
    (para,) = _code(
        "ADD 1 TO N",
        "    ON SIZE ERROR DISPLAY 'E'",
        "    NOT ON SIZE ERROR DISPLAY 'K'",
        "END-ADD",
        "STOP RUN.",
    ).paragraphs
    first = para.blocks[0]
    assert isinstance(first.instrs[0], Compute)
    term = first.terminator
    assert isinstance(term, Branch) and isinstance(term.cond, SizeError)
    blocks = {b.id: b for b in para.blocks}
    on, off = blocks[term.if_true], blocks[term.if_false]
    assert isinstance(on.terminator, Jump) and isinstance(off.terminator, Jump)
    assert on.terminator.target == off.terminator.target


def test_paragraph_naming_and_fall_through():
    program = _code(
        "DISPLAY 'FIRST'.",
        "A-SEC SECTION.",
        "    DISPLAY 'IN-SECTION'.",
        "P1.",
        "    CONTINUE.",
        "B-SEC SECTION.",
        "P1.",
        "    PERFORM P1.",
    )
    assert [p.name for p in program.paragraphs] == ["$ENTRY", "A-SEC", "P1 OF A-SEC", "P1 OF B-SEC"]
    assert program.entry_paragraph == "$ENTRY"
    ends = [p.blocks[-1].terminator for p in program.paragraphs]
    assert [e.next_para for e in ends if isinstance(e, ParaEnd)] == [
        "A-SEC",
        "P1 OF A-SEC",
        "P1 OF B-SEC",
        None,
    ]
    call = program.paragraphs[-1].blocks[0].instrs[0]
    assert isinstance(call, PerformCall) and call.para == "P1 OF B-SEC"  # local paragraph wins


def test_perform_section_calls_first_thru_last_paragraph():
    program = _code("PERFORM S.", "S SECTION.", "A.", "CONTINUE.", "B.", "CONTINUE.")
    call = program.paragraphs[0].blocks[0].instrs[0]
    assert isinstance(call, PerformCall) and (call.para, call.thru) == ("A", "B")


def test_condition_names_and_set_true():
    program = _code(
        "SET F-Y TO TRUE", "IF F-Y DISPLAY 'Y' END-IF.", data=("01 F PIC X.", "   88 F-Y VALUE 'Y'.")
    )
    first = program.paragraphs[0].blocks[0]
    assert isinstance(first.instrs[0], SetTrue) and first.instrs[0].condition == program.conditions[0].id
    assert isinstance(first.terminator, Branch) and isinstance(first.terminator.cond, CondName)


def test_statements_after_stop_run_are_kept_in_an_unreachable_block():
    (para,) = _code("STOP RUN", "DISPLAY 'NEVER'.").paragraphs
    assert isinstance(para.blocks[0].terminator, Stop)
    assert isinstance(para.blocks[1].instrs[0], Display)


def test_unsupported_display_upon_is_cs9001():
    result = _compile(
        "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. T.\n"
        "       PROCEDURE DIVISION.\n           DISPLAY 'X' UPON SYSERR.\n"
    )
    assert not result.ok and result.program is None
    assert [(d.code, d.message) for d in result.diagnostics] == [
        ("CS9001", "unsupported: DISPLAY UPON SYSERR")
    ]


@pytest.mark.parametrize(
    ("source", "code"),
    [
        (
            HEAD + "           MOVE.\n",
            "CS2001",
        ),
        (
            HEAD + "           MOVE 1 TO Q.\n",
            "CS3010",
        ),
        ("       COPY NOPE.\n", "CS1001"),
    ],
)
def test_errors_stop_the_pipeline(source: str, code: str) -> None:
    result = _compile(source)
    assert not result.ok and result.program is None
    assert result.diagnostics[0].code == code


def test_warnings_do_not_stop_the_pipeline():
    result = _compile(
        "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. T.\n       DATA DIVISION.\n"
        "       WORKING-STORAGE SECTION.\n       01 V PIC X(2) VALUE 'ABC'.\n"
        "       PROCEDURE DIVISION.\n           STOP RUN.\n"
    )
    assert result.ok and result.program is not None
    assert [d.severity for d in result.diagnostics] == ["warning"]
