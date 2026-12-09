"""Tests for semantic analysis (C-05).

Every expected message and severity was produced by GnuCOBOL 3.1.2
(`cobolstudio/gnucobol` image) on the same declarations and statements.
"""

from pathlib import Path

import pytest

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.common import SrcLoc
from cobolstudio.contracts.ir import Condition88, DataItem
from cobolstudio.core import ast
from cobolstudio.core.lexer import tokenize
from cobolstudio.core.parser import parse
from cobolstudio.core.preprocess import preprocess
from cobolstudio.core.semantic import SemanticResult, analyze

SAMPLES = Path(__file__).resolve().parents[3] / "samples"

DATA = [
    "01 R1.",
    "   05 X PIC 9.",
    "   05 T OCCURS 3.",
    "      10 E PIC 9.",
    "      10 F PIC X.",
    "01 R2.",
    "   05 G.",
    "      10 X PIC 9.",
    "01 M.",
    "   05 ROW OCCURS 2.",
    "      10 CELL PIC 9 OCCURS 3.",
    "01 N PIC 9(3).",
    "01 D PIC 9V9.",
    "01 AL PIC X(3).",
    "01 AB PIC A(3).",
    "01 FL PIC X.",
    "   88 FL-Y VALUE 'Y'.",
]


def _analyze_source(source: str) -> SemanticResult:
    lines = preprocess(SourceBundle(files={"P.cbl": source}, main="P.cbl")).lines
    parsed = parse(tokenize(lines).tokens)
    assert parsed.program is not None, parsed.diagnostics
    assert parsed.ok, parsed.diagnostics
    return analyze(parsed.program)


def _program(data: list[str], procedure: list[str]) -> SemanticResult:
    lines = [
        "IDENTIFICATION DIVISION.",
        "PROGRAM-ID. S.",
        "DATA DIVISION.",
        "WORKING-STORAGE SECTION.",
        *data,
        "PROCEDURE DIVISION.",
        "P0.",
        *procedure,
    ]
    return _analyze_source("".join(f"       {line}\n" for line in lines))


def _run(*procedure: str) -> SemanticResult:
    return _program(DATA, [*procedure, "STOP RUN."])


def _messages(result: SemanticResult) -> list[tuple[str, str]]:
    return [(d.code, d.message) for d in result.diagnostics]


def test_hello_sample_is_clean():
    result = _analyze_source((SAMPLES / "hello" / "HELLO.cbl").read_text())
    assert result.ok and result.diagnostics == []


def test_valid_references_produce_no_diagnostics():
    result = _program(
        DATA,
        [
            "MOVE 1 TO X OF R1 X IN G OF R2 E(2) CELL(1 3)",
            "MOVE AL(1:2) TO N(2:1)",
            "MOVE R1 TO N",
            "MOVE 'AB' TO N",
            "MOVE N TO AL",
            "MOVE HIGH-VALUES TO N",
            "COMPUTE N = E(1) + D * 2",
            "ADD 1 TO N",
            "IF FL-Y OR N = 1 OR AL = N DISPLAY AL END-IF",
            "SET FL-Y TO TRUE",
            "PERFORM P1",
            "PERFORM S1.",
            "P1.",
            "    CONTINUE.",
            "S1 SECTION.",
            "P9.",
            "    CONTINUE.",
        ],
    )
    assert _messages(result) == []


@pytest.mark.parametrize(
    ("statement", "code", "message"),
    [
        ("MOVE 1 TO Q", "CS3010", "'Q' is not defined"),
        ("MOVE 1 TO X", "CS3011", "'X' is ambiguous; needs qualification"),
        ("MOVE 1 TO X OF NOPE", "CS3010", "'X IN NOPE' is not defined"),
        ("MOVE 1 TO E", "CS3012", "'E' requires one subscript"),
        ("MOVE 1 TO E(1 2)", "CS3012", "'E' requires one subscript"),
        ("MOVE CELL(1) TO N", "CS3012", "'CELL' requires 2 subscripts"),
        ("MOVE 1 TO N(1)", "CS3012", "'N' cannot be subscripted"),
        ("MOVE 1 TO E(4)", "CS3013", "subscript of 'E' out of bounds: 4"),
        ("MOVE 1 TO E(0)", "CS3013", "subscript of 'E' out of bounds: 0"),
        ("MOVE CELL(AL 1) TO N", "CS3015", "'AL' is not an integer value"),
        ("MOVE AL(4:1) TO N", "CS3013", "offset of 'AL' out of bounds: 4"),
        ("MOVE AL(0:1) TO N", "CS3013", "offset of 'AL' out of bounds: 0"),
        ("MOVE AL(1:4) TO N", "CS3013", "length of 'AL' out of bounds: 4"),
        ("MOVE AL(2:3) TO N", "CS3013", "length of 'AL' out of bounds: 3"),
        ("MOVE 1 TO FL-Y", "CS3014", "condition-name not allowed here: 'FL-Y'"),
        ("DISPLAY FL-Y", "CS3014", "condition-name not allowed here: 'FL-Y'"),
        ("ACCEPT FL-Y", "CS3014", "condition-name not allowed here: 'FL-Y'"),
        ("INITIALIZE FL-Y", "CS3014", "condition-name not allowed here: 'FL-Y'"),
        ("SET FL TO TRUE", "CS3014", "invalid SET statement"),
        ("IF FL DISPLAY 'A' END-IF", "CS3014", "invalid expression"),
        ("ADD 1 TO AL", "CS3015", "'AL' is not a numeric name"),
        ("ADD AL TO N", "CS3015", "'AL' is not a numeric value"),
        ("ADD 1 TO R1", "CS3015", "'R1' is not a numeric name"),
        ("COMPUTE N = AL", "CS3015", "'AL' is not a numeric value"),
        ("COMPUTE AL = 1", "CS3015", "'AL' is not a numeric or numeric-edited name"),
        ("MOVE SPACES TO N", "CS3016", "MOVE of figurative constant SPACE to numeric item used"),
        ("MOVE AB TO N", "CS3016", "invalid MOVE statement"),
        ("MOVE ZERO TO AB", "CS3016", "invalid MOVE statement"),
        ("MOVE 12 TO AB", "CS3016", "invalid MOVE statement"),
        ("MOVE N TO AB", "CS3016", "invalid MOVE statement"),
        ("MOVE D TO AL", "CS3016", "invalid MOVE statement"),
        ("PERFORM NOPE", "CS3010", "'NOPE' is not defined"),
        ("PERFORM P0 THRU NOPE2", "CS3010", "'NOPE2' is not defined"),
        (
            "PERFORM VARYING AL FROM 1 BY 1 UNTIL N > 3 CONTINUE END-PERFORM",
            "CS3015",
            "PERFORM VARYING 'AL' is not a numeric field",
        ),
    ],
)
def test_errors_match_gnucobol(statement: str, code: str, message: str) -> None:
    result = _run(statement)
    assert not result.ok
    assert _messages(result) == [(code, message)]
    diag = result.diagnostics[0]
    assert diag.src is not None and diag.src.line == 24  # the statement's line
    assert diag.hint


def test_hints_name_the_fix():
    ambiguous = _run("MOVE 1 TO X").diagnostics[0]
    assert ambiguous.hint == "qualify it with OF: X IN R1, X IN G IN R2"
    typo = _run("MOVE 1 TO CEL(1 1)").diagnostics[0]
    assert typo.hint == "did you mean CELL?"


@pytest.mark.parametrize(
    ("entry", "severity", "message"),
    [
        ("01 V PIC 9(2) VALUE 'AB'.", "warning", "numeric value is expected"),
        ("01 V PIC X(2) VALUE 'ABC'.", "warning", "value size exceeds data size"),
        ("01 V PIC 9(2) VALUE 123.", "warning", "value size exceeds data size"),
        ("01 V PIC X(2) VALUE 12.", "warning", "alphanumeric value is expected"),
        ("01 V PIC 9V9 VALUE 1.25.", "warning", "value size exceeds data size"),
        ("01 V PIC PP99 VALUE .5.", "warning", "value size exceeds data size"),
        ("01 V PIC 9 VALUE -1.", "error", "data item not signed"),
        ("01 V PIC 9(2) VALUE SPACES.", "error", "invalid VALUE clause"),
    ],
)
def test_value_clauses_match_gnucobol(entry: str, severity: str, message: str) -> None:
    result = _program([entry], ["STOP RUN."])
    assert [(d.code, d.severity, d.message) for d in result.diagnostics] == [("CS3017", severity, message)]
    assert result.ok is (severity == "warning")


def test_valid_values_are_quiet():
    entries = [
        "01 A PIC S9(3)V99 VALUE -12.5.",
        "01 B PIC X(2) VALUE ZERO.",
        "01 C PIC 9(2) VALUE HIGH-VALUE.",
        "01 D PIC 9V99 VALUE .5.",
        "01 E PIC X(3) VALUE 'AB'.",
        "01 F PIC PP99 VALUE 0.",
        "01 G PIC PP99 VALUE .0012.",
        "01 H PIC 9(2) VALUE 007.",
    ]
    assert _program(entries, ["STOP RUN."]).diagnostics == []


def test_abbreviated_88_object_is_rewritten_to_a_condition():
    # GnuCOBOL: with A=3 and FL='Y', "A = 1 OR FL-Y" is true, so FL-Y is a condition.
    result = _run("IF N = 1 OR FL-Y CONTINUE END-IF", "IF N = 1 OR D CONTINUE END-IF")
    assert result.ok
    body = result.program.paragraphs[0].body
    first, second = body[0], body[1]
    assert isinstance(first, ast.If) and isinstance(first.cond, ast.Logic)
    assert isinstance(first.cond.operands[1], ast.CondRef)
    assert isinstance(second, ast.If) and isinstance(second.cond, ast.Logic)
    rewritten = second.cond.operands[1]
    assert isinstance(rewritten, ast.Compare) and rewritten.abbreviated  # D is data: stays a comparison


def test_paragraphs_sections_and_local_precedence():
    result = _program(
        ["01 N PIC 9."],
        [
            "PERFORM P1.",
            "PERFORM A-SEC.",
            "A-SEC SECTION.",
            "P1.",
            "    PERFORM P1.",
            "P2.",
            "    CONTINUE.",
            "B-SEC SECTION.",
            "P1.",
            "    PERFORM P1.",
        ],
    )
    # P0 is outside any section, so PERFORM P1 there is ambiguous; inside a
    # section the local P1 wins.
    assert _messages(result) == [("CS3011", "'P1' is ambiguous; needs qualification")]
    assert result.diagnostics[0].hint == "defined as P1 IN A-SEC, P1 IN B-SEC; rename one of them"
    first, last = result.symbols.perform_targets("A-SEC", None)[0]
    assert (first.name, last.name) == ("P1", "P2")


def test_duplicate_paragraphs_in_one_section_are_ambiguous_at_use():
    # GnuCOBOL: "'P1' is ambiguous; needs qualification" (duplicates alone are fine).
    result = _program(["01 N PIC 9."], ["PERFORM P1.", "P1.", "CONTINUE.", "P1.", "CONTINUE."])
    assert _messages(result) == [("CS3011", "'P1' is ambiguous; needs qualification")]


def test_symbols_resolve_for_lowering():
    result = _run("CONTINUE")
    symbols = result.symbols
    src = SrcLoc(file="P.cbl", line=1)
    cell = symbols.resolve(ast.Name(name="CELL", src=src))
    assert isinstance(cell, DataItem) and symbols.dimensions(cell) == [2, 3]
    flag = symbols.resolve(ast.Name(name="fl-y", src=src))
    assert isinstance(flag, Condition88)
    assert symbols.resolve(ast.Name(name="X", src=src)) is None  # ambiguous
    assert symbols.resolve(ast.Name(name="FILLER", src=src)) is None


def test_layout_errors_come_first_and_block_ok():
    result = _program(["01 A PIC SX."], ["MOVE 1 TO Q."])
    assert [d.code for d in result.diagnostics] == ["CS3001", "CS3010"]
    assert not result.ok
