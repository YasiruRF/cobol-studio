"""Tests for the recursive-descent parser (C-04).

Grammar facts marked "GnuCOBOL" were checked with GnuCOBOL 3.1.2
(`cobolstudio/gnucobol` image) on the same source.
"""

from pathlib import Path

import pytest

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.ir import FigLit, NumLit, StrLit
from cobolstudio.core import ast
from cobolstudio.core.compiler import compile_bundle
from cobolstudio.core.layout import layout
from cobolstudio.core.lexer import tokenize
from cobolstudio.core.parser import ParseResult, parse
from cobolstudio.core.preprocess import preprocess

SAMPLES = Path(__file__).resolve().parents[3] / "samples"

HEADER = ["IDENTIFICATION DIVISION.", "PROGRAM-ID. T."]


def _parse_source(source: str) -> ParseResult:
    lines = preprocess(SourceBundle(files={"P.cbl": source}, main="P.cbl")).lines
    return parse(tokenize(lines).tokens)


def _parse(*lines: str) -> ParseResult:
    return _parse_source("".join(f"       {line}\n" for line in lines))


def _stmts(*lines: str) -> tuple[ast.Stmt, ...]:
    result = _parse(*HEADER, "PROCEDURE DIVISION.", *lines)
    assert result.ok, result.diagnostics
    assert result.program is not None
    return result.program.paragraphs[0].body


def _stmt(*lines: str) -> ast.Stmt:
    return _stmts(*lines)[0]


def _cond(text: str) -> ast.Cond:
    stmt = _stmt(f"IF {text} CONTINUE END-IF.")
    assert isinstance(stmt, ast.If)
    return stmt.cond


def _codes(result: ParseResult) -> list[str]:
    return [d.code for d in result.diagnostics]


def _show(node: object) -> str:
    """Compact text form of expressions / conditions for readable asserts."""
    if isinstance(node, ast.Name):
        text = node.name + "".join(f" OF {q}" for q in node.qualifiers)
        if node.subscripts:
            text += "(" + " ".join(_show(s) for s in node.subscripts) + ")"
        if node.refmod:
            start, length = node.refmod
            text += f"({_show(start)}:{_show(length) if length else ''})"
        return text
    if isinstance(node, ast.Lit):
        return str(node.value.value)
    if isinstance(node, ast.BinOp):
        return f"({_show(node.left)} {node.op} {_show(node.right)})"
    if isinstance(node, ast.Neg):
        return f"-{_show(node.operand)}"
    if isinstance(node, ast.Compare):
        return f"[{_show(node.left)} {node.op} {_show(node.right)}{'?' if node.abbreviated else ''}]"
    if isinstance(node, ast.ClassCond):
        return f"[{_show(node.operand)} IS {node.test}]"
    if isinstance(node, ast.CondRef):
        return f"[{_show(node.name)}]"
    if isinstance(node, ast.Logic):
        return "(" + f" {node.op} ".join(_show(o) for o in node.operands) + ")"
    if isinstance(node, ast.NotCond):
        return f"NOT {_show(node.operand)}"
    raise AssertionError(node)


def _compute_expr(text: str) -> str:
    stmt = _stmt(f"COMPUTE X = {text}.")
    assert isinstance(stmt, ast.Compute)
    return _show(stmt.expr)


# ---------------------------------------------------------------- program structure


def test_hello_sample():
    result = _parse_source((SAMPLES / "hello" / "HELLO.cbl").read_text())
    assert result.ok
    program = result.program
    assert program is not None
    assert program.program_id == "HELLO"
    assert [(e.level, e.name, e.pic, e.value) for e in program.data] == [
        (1, "WS-COUNT", "9(2)", NumLit(value="0"))
    ]
    (para,) = program.paragraphs
    assert para.name == "MAIN-PARA"
    perform, display, stop = para.body
    assert isinstance(perform, ast.Perform) and isinstance(perform.loop, ast.Times)
    assert _show(perform.loop.count) == "3"
    assert perform.body is not None and isinstance(perform.body[0], ast.Arithmetic)
    assert isinstance(display, ast.Display) and [_show(i) for i in display.items] == [
        "HELLO FROM COBOL STUDIO ",
        "WS-COUNT",
    ]
    assert isinstance(stop, ast.Stop) and stop.kind == "STOP RUN"


def test_statements_before_first_paragraph_and_sections():
    # GnuCOBOL accepts statements directly after PROCEDURE DIVISION.
    result = _parse(
        *HEADER,
        "PROCEDURE DIVISION.",
        "    DISPLAY 'A'.",
        "MAIN SECTION.",
        "P1.",
        "    DISPLAY 'B'.",
        "    DISPLAY 'C'.",
        "P2.",
    )
    assert result.ok and result.program is not None
    assert [(p.name, p.section, len(p.body)) for p in result.program.paragraphs] == [
        (None, None, 1),
        ("P1", "MAIN", 2),
        ("P2", "MAIN", 0),
    ]


def test_environment_division_and_identification_paragraphs_are_skipped():
    result = _parse(
        *HEADER,
        "AUTHOR. ME.",
        "ENVIRONMENT DIVISION.",
        "CONFIGURATION SECTION.",
        "SOURCE-COMPUTER. X.",
        "PROCEDURE DIVISION.",
        "    GOBACK.",
    )
    assert result.ok


# ---------------------------------------------------------------- data division


def test_data_division_entries_feed_layout():
    result = _parse(
        *HEADER,
        "DATA DIVISION.",
        "WORKING-STORAGE SECTION.",
        "01  LOAN-REC.",
        "    05  BAL      PIC S9(7)V99 COMP-3 VALUE ZERO.",
        "    05  RATE     PICTURE IS 9V9(4) USAGE IS COMPUTATIONAL-3.",
        "    05  TERMS    PIC 9(3) BINARY.",
        "    05  HIST     OCCURS 12 TIMES.",
        "        10  AMT  PIC 9(5).",
        "    05  ALT      REDEFINES HIST PIC X(60).",
        "    05  FILLER   PIC X(2) VALUE SPACES.",
        "    05  STATUS-F PIC X VALUE 'A'.",
        "        88  ACTIVE   VALUE 'A' 'B'.",
        "        88  IN-RANGE VALUES ARE 'C' THRU 'F'.",
        "LINKAGE SECTION.",
        "01  PARM PIC X(4).",
        "PROCEDURE DIVISION USING PARM.",
    )
    assert result.ok and result.program is not None
    data = result.program.data
    assert [(e.level, e.name, e.pic, e.usage, e.occurs, e.redefines) for e in data[:8]] == [
        (1, "LOAN-REC", None, None, None, None),
        (5, "BAL", "S9(7)V99", "COMP-3", None, None),
        (5, "RATE", "9V9(4)", "COMP-3", None, None),
        (5, "TERMS", "9(3)", "COMP", None, None),
        (5, "HIST", None, None, 12, None),
        (10, "AMT", "9(5)", None, None, None),
        (5, "ALT", "X(60)", None, None, "HIST"),
        (5, "FILLER", "X(2)", None, None, None),
    ]
    assert data[1].value == FigLit(value="ZERO")
    assert data[7].value == FigLit(value="SPACE")
    assert data[9].values == (StrLit(value="A"), StrLit(value="B"))
    assert data[10].ranges == ((StrLit(value="C"), StrLit(value="F")),)
    assert data[-1].section == "LINKAGE"

    laid_out = layout(list(data))
    assert laid_out.ok, laid_out.diagnostics
    assert laid_out.records[0].length == 5 + 3 + 2 + 60 + 2 + 1


def test_unsupported_data_clauses_and_sections():
    result = _parse(
        *HEADER,
        "DATA DIVISION.",
        "FILE SECTION.",
        "FD  IN-FILE.",
        "01  IN-REC PIC X(80).",
        "WORKING-STORAGE SECTION.",
        "01  T.",
        "    05 E PIC X OCCURS 3 INDEXED BY I.",
        "01  N PIC S9(3) SIGN LEADING SEPARATE.",
        "01  OK-ITEM PIC X.",
        "PROCEDURE DIVISION.",
    )
    assert _codes(result) == ["CS9001", "CS9001", "CS9001"]
    assert result.program is not None
    assert [e.name for e in result.program.data] == ["T", "OK-ITEM"]


# ---------------------------------------------------------------- expressions


def test_expression_precedence_matches_gnucobol():
    # GnuCOBOL: 2 ** 3 ** 2 = 512 (right-assoc); - 2 ** 2 = 4 (unary binds tightest).
    assert _compute_expr("2 ** 3 ** 2") == "(2 ** (3 ** 2))"
    assert _compute_expr("- 2 ** 2") == "(-2 ** 2)"
    assert _compute_expr("10 - 4 - 3") == "((10 - 4) - 3)"
    assert _compute_expr("A + B * C / D") == "(A + ((B * C) / D))"
    assert _compute_expr("(A + B) * -C") == "((A + B) * -C)"
    assert _compute_expr("A - -1.5") == "(A - -1.5)"


def test_names_with_qualifiers_subscripts_and_refmod():
    stmt = _stmt("MOVE X OF G IN R (I, J + 1) TO Y (2) (3:4) Z (1:).")
    assert isinstance(stmt, ast.Move)
    assert _show(stmt.source) == "X OF G OF R(I (J + 1))"
    assert [_show(t) for t in stmt.targets] == ["Y(2)(3:4)", "Z(1:)"]


# ---------------------------------------------------------------- conditions


def test_relations_and_word_operators():
    assert _show(_cond("A = B")) == "[A = B]"
    assert _show(_cond("A IS NOT EQUAL TO 1")) == "[A <> 1]"
    assert _show(_cond("A GREATER THAN OR EQUAL TO B")) == "[A >= B]"
    assert _show(_cond("A IS LESS B")) == "[A < B]"
    assert _show(_cond("A NOT > B")) == "[A <= B]"
    assert _show(_cond("A + 1 >= B * 2")) == "[(A + 1) >= (B * 2)]"


def test_class_sign_and_condition_names():
    assert _show(_cond("A IS NUMERIC")) == "[A IS NUMERIC]"
    assert _show(_cond("A NOT ALPHABETIC")) == "NOT [A IS ALPHABETIC]"
    assert _show(_cond("A IS ZERO")) == "[A IS ZERO]"
    assert _show(_cond("A = ZERO")) == "[A = ZERO]"
    assert _show(_cond("NOT IS-DONE")) == "NOT [IS-DONE]"


def test_logic_precedence_and_parentheses():
    assert _show(_cond("A = 1 OR B = 2 AND C = 3")) == "([A = 1] OR ([B = 2] AND [C = 3]))"
    assert _show(_cond("(A = 1 OR B = 2) AND C = 3")) == "(([A = 1] OR [B = 2]) AND [C = 3])"
    assert _show(_cond("(A + B) > C")) == "[(A + B) > C]"


def test_abbreviated_relations_match_gnucobol():
    # GnuCOBOL accepts all of these (A=3): RANGE OK, OR-LIT OK, NOT-ABBR TRUE.
    assert _show(_cond("A > 1 AND < 5")) == "([A > 1] AND [A < 5])"
    assert _show(_cond("A = 1 OR 3")) == "([A = 1] OR [A = 3])"
    assert _show(_cond("A NOT = 1 AND 2")) == "([A <> 1] AND [A <> 2])"
    assert _show(_cond("A = 1 OR NOT = 2")) == "([A = 1] OR [A <> 2])"
    # A bare name could be an 88-level (GnuCOBOL then reads a condition name):
    # it is marked for semantic analysis to decide.
    assert _show(_cond("A = 1 OR F-YES")) == "([A = 1] OR [A = F-YES?])"


# ---------------------------------------------------------------- statements


def test_if_else_nesting_and_period_closes_scopes():
    body = _stmts(
        "IF A = 1",
        "    IF B = 2 DISPLAY 'X' ELSE DISPLAY 'Y'",
        "ELSE",
        "    DISPLAY 'Z'.",
        "DISPLAY 'AFTER'.",
    )
    outer, after = body
    assert isinstance(outer, ast.If) and isinstance(after, ast.Display)
    # The first ELSE binds to the inner IF, the second to the outer one;
    # the period closes both IFs.
    (inner,) = outer.then
    assert isinstance(inner, ast.If) and len(inner.else_) == 1
    assert len(outer.else_) == 1


def test_if_with_end_if_and_then():
    outer, after = _stmts("IF A = 1 THEN IF B = 2 CONTINUE END-IF ELSE DISPLAY 'E' END-IF", "DISPLAY 'N'.")
    assert isinstance(outer, ast.If) and len(outer.else_) == 1
    assert isinstance(after, ast.Display)


def test_arithmetic_forms():
    add = _stmt("ADD A B TO C ROUNDED D.")
    assert isinstance(add, ast.Arithmetic)
    assert (add.verb, add.preposition, [_show(o) for o in add.operands]) == ("ADD", "TO", ["A", "B"])
    assert [(_show(t.target), t.rounded) for t in add.second] == [("C", True), ("D", False)]

    giving = _stmt("ADD A B GIVING C.")  # GnuCOBOL: valid without TO
    assert isinstance(giving, ast.Arithmetic) and giving.preposition is None and len(giving.giving) == 1

    sub = _stmt("SUBTRACT 1 FROM X GIVING Y ROUNDED.")
    assert isinstance(sub, ast.Arithmetic) and sub.giving[0].rounded

    div = _stmt("DIVIDE A BY 3 GIVING Q REMAINDER R.")
    assert isinstance(div, ast.Arithmetic) and div.remainder is not None and div.remainder.name == "R"

    mul = _stmt("MULTIPLY RATE BY BAL.")
    assert isinstance(mul, ast.Arithmetic) and mul.preposition == "BY" and not mul.giving


def test_size_error_handlers_and_scope_terminator():
    stmt, after = _stmts(
        "COMPUTE X ROUNDED = A / B",
        "    ON SIZE ERROR DISPLAY 'OVF' MOVE 0 TO X",
        "    NOT ON SIZE ERROR DISPLAY 'OK'",
        "END-COMPUTE",
        "DIVIDE A INTO B SIZE ERROR CONTINUE END-DIVIDE.",
    )
    assert isinstance(stmt, ast.Compute) and stmt.targets[0].rounded
    assert stmt.on_size_error is not None and len(stmt.on_size_error) == 2
    assert stmt.not_on_size_error is not None and len(stmt.not_on_size_error) == 1
    assert isinstance(after, ast.Arithmetic) and after.on_size_error is not None


def test_evaluate_forms():
    stmt = _stmt(
        "EVALUATE TRUE",
        "    WHEN A > 1",
        "    WHEN B = 2 DISPLAY 'X'",
        "    WHEN OTHER DISPLAY 'O'",
        "END-EVALUATE.",
    )
    assert isinstance(stmt, ast.Evaluate) and stmt.subjects == (True,)
    (when,) = stmt.whens
    assert len(when.alternatives) == 2 and isinstance(when.alternatives[0][0], ast.WhenCond)
    assert stmt.other is not None and len(stmt.other) == 1

    multi = _stmt(
        "EVALUATE X ALSO Y",
        "    WHEN 1 THRU 5 ALSO ANY CONTINUE",
        "    WHEN NOT 'A' ALSO TRUE CONTINUE.",
    )
    assert isinstance(multi, ast.Evaluate) and len(multi.subjects) == 2
    first, second = (w.alternatives[0] for w in multi.whens)
    assert isinstance(first[0], ast.WhenValue) and first[0].thru is not None
    assert isinstance(first[1], ast.WhenAny)
    assert isinstance(second[0], ast.WhenValue) and second[0].negated
    assert second[1] == ast.WhenBool(value=True)


def test_perform_forms():
    para, thru, times, until, varying, inline = _stmts(
        "PERFORM P1",
        "PERFORM P1 THRU P9",
        "PERFORM P1 N TIMES",
        "PERFORM P1 WITH TEST AFTER UNTIL DONE",
        "PERFORM VARYING I FROM 1 BY 1 UNTIL I > 10 DISPLAY I END-PERFORM",
        "PERFORM N TIMES CONTINUE END-PERFORM.",
    )
    assert isinstance(para, ast.Perform) and (para.para, para.body, para.loop) == ("P1", None, None)
    assert isinstance(thru, ast.Perform) and thru.thru == "P9"
    assert isinstance(times, ast.Perform) and isinstance(times.loop, ast.Times)
    assert isinstance(until, ast.Perform) and isinstance(until.loop, ast.Until) and until.loop.test_after
    assert isinstance(varying, ast.Perform) and isinstance(varying.loop, ast.Varying)
    assert varying.para is None and varying.body is not None
    assert isinstance(inline, ast.Perform) and isinstance(inline.loop, ast.Times) and inline.para is None


def test_display_accept_set_initialize_exit():
    display, accept, set_, init, exit_, goback = _stmts(
        "DISPLAY 'A' X UPON CONSOLE WITH NO ADVANCING END-DISPLAY",
        "ACCEPT D FROM DATE",
        "SET IS-DONE IS-OK TO TRUE",
        "INITIALIZE A B",
        "EXIT PROGRAM",
        "GOBACK.",
    )
    assert isinstance(display, ast.Display)
    assert (len(display.items), display.upon, display.no_advancing) == (2, "CONSOLE", True)
    assert isinstance(accept, ast.Accept) and accept.source == "DATE"
    assert isinstance(set_, ast.SetTrue) and [n.name for n in set_.names] == ["IS-DONE", "IS-OK"]
    assert isinstance(init, ast.Initialize) and len(init.targets) == 2
    assert isinstance(exit_, ast.Stop) and exit_.kind == "EXIT PROGRAM"
    assert isinstance(goback, ast.Stop) and goback.kind == "GOBACK"


# ---------------------------------------------------------------- errors


def test_inline_perform_without_end_perform_is_cs2002():
    # GnuCOBOL: "PERFORM statement not terminated by END-PERFORM".
    result = _parse(*HEADER, "PROCEDURE DIVISION.", "PERFORM 2 TIMES", "    DISPLAY 'X'.", "STOP RUN.")
    assert _codes(result) == ["CS2002"]
    assert result.diagnostics[0].src is not None and result.diagnostics[0].src.line == 4  # the PERFORM line


def test_syntax_error_recovers_at_next_sentence():
    result = _parse(*HEADER, "PROCEDURE DIVISION.", "MOVE A B.", "DISPLAY 'OK'.")
    assert _codes(result) == ["CS2001"]
    assert "expected TO" in result.diagnostics[0].message
    assert result.program is not None
    assert isinstance(result.program.paragraphs[0].body[0], ast.Display)


def test_unsupported_statements_are_cs9001_without_crashing():
    result = _parse(
        *HEADER,
        "PROCEDURE DIVISION.",
        "GO TO P1.",
        "IF A = 1 NEXT SENTENCE END-IF.",
        "MOVE CORRESPONDING A TO B.",
        "INSPECT A TALLYING N FOR ALL 'X'.",
        "SET I UP BY 1.",
        "DISPLAY 'STILL HERE'.",
    )
    assert _codes(result) == ["CS9001"] * 5
    assert [d.message for d in result.diagnostics] == [
        "unsupported: GO statement",
        "unsupported: NEXT SENTENCE",
        "unsupported: MOVE CORRESPONDING",
        "unsupported: INSPECT statement",
        "unsupported: SET other than SET condition TO TRUE",
    ]
    assert result.program is not None and len(result.program.paragraphs[0].body) == 1


def test_missing_identification_division():
    result = _parse("PROCEDURE DIVISION.")
    assert result.program is None and not result.ok
    assert _codes(result) == ["CS2001"]


@pytest.mark.parametrize("count", ["3.5", "-5", "+2"])
def test_occurs_count_must_be_a_positive_integer(count: str):
    # Issue #26: these used to crash compile_bundle with ValueError / ValidationError.
    source = "".join(
        f"       {line}\n"
        for line in (
            *HEADER,
            "DATA DIVISION.",
            "WORKING-STORAGE SECTION.",
            "01 T.",
            f"   05 E PIC X OCCURS {count} TIMES.",
            "PROCEDURE DIVISION.",
            "STOP RUN.",
        )
    )
    result = compile_bundle(SourceBundle(files={"P.cbl": source}, main="P.cbl"))
    assert not result.ok
    assert any(d.code == "CS2001" and "positive integer" in d.message for d in result.diagnostics)


def test_divide_remainder_without_giving_is_a_syntax_error():
    # GnuCOBOL rejects this too (issue #33).
    result = _parse(*HEADER, "PROCEDURE DIVISION.", "DIVIDE A INTO B REMAINDER R.")
    assert "CS2001" in _codes(result)
    assert any("REMAINDER requires GIVING" in d.message for d in result.diagnostics)
