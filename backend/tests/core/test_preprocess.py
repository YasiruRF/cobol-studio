"""Tests for the fixed-format preprocessor (C-01).

Covers: fixed-format column parsing, comments, continuations, COPY expansion,
nested COPY, missing/circular copybooks (CS1001), and SrcLoc accuracy.
"""

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.common import SrcLoc
from cobolstudio.core.preprocess import PreprocessResult, preprocess

CS1001 = "CS1001"


def _bundle(files: dict[str, str], main: str) -> SourceBundle:
    return SourceBundle(files=files, main=main)


def _texts(result: PreprocessResult) -> list[str]:
    return [line.text for line in result.lines]


def _locs(result: PreprocessResult) -> list[SrcLoc]:
    return [line.src for line in result.lines]


# ---------------------------------------------------------------- fixed format


def test_sequence_area_and_indicator_stripped():
    result = preprocess(_bundle({"PROG.cbl": "000010 DISPLAY 'HELLO'.\n"}, "PROG.cbl"))
    assert result.ok
    assert _texts(result) == ["DISPLAY 'HELLO'."]


def test_code_area_cols_8_to_72_kept():
    # Cols 1-6 spaces, col 7 space, code starts at col 8.
    line = "       " + "DISPLAY X."  # 7 spaces then code
    result = preprocess(_bundle({"PROG.cbl": line}, "PROG.cbl"))
    assert _texts(result) == ["DISPLAY X."]


def test_star_comment_lines_dropped():
    source = "      * this is a comment\n       DISPLAY 'A'.\n      / another comment\n       DISPLAY 'B'.\n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    assert _texts(result) == ["DISPLAY 'A'.", "DISPLAY 'B'."]


def test_blank_lines_dropped():
    source = "       DISPLAY 'A'.\n\n       DISPLAY 'B'.\n   \n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    assert _texts(result) == ["DISPLAY 'A'.", "DISPLAY 'B'."]


def test_continuation_of_word_joins_at_first_nonblank():
    # Not inside a literal: continuation text follows the last non-blank char.
    source = "       MOVE WS-TOT\n      -       AL TO X.\n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    assert _texts(result) == ["MOVE WS-TOTAL TO X."]


def test_continuation_of_open_literal_keeps_spaces_to_col_72():
    # Open literal runs to col 72; resumes after the continuation line's quote.
    first = "       DISPLAY 'HELLO"  # literal opens at col 15, ends at col 72
    source = first + "\n      -    ' WORLD'.\n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    pad = " " * (72 - len(first))
    assert _texts(result) == ["DISPLAY 'HELLO" + pad + " WORLD'."]


def test_continuation_across_three_lines():
    source = '       DISPLAY "AB\n      -    "CD\n      -    "EF".\n'
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    text = _texts(result)[0]
    assert text.startswith('DISPLAY "AB') and text.endswith('EF".')
    assert text.split('"')[1].replace(" ", "") == "ABCDEF"


def test_orphan_continuation_kept_with_cs1004_warning():
    # GnuCOBOL 3.1.2 warns and treats the line as normal code.
    source = "      - STOP RUN.\n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    assert result.ok
    assert _texts(result) == [" STOP RUN."]
    diag = result.diagnostics[0]
    assert (diag.code, diag.severity, diag.src.line, diag.src.col) == ("CS1004", "warning", 1, 7)


def test_debug_lines_are_dropped():
    source = "      D    DISPLAY 'DBG'.\n       STOP RUN.\n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    assert _texts(result) == ["STOP RUN."]


def test_tabs_expand_to_8_column_stops():
    result = preprocess(_bundle({"PROG.cbl": "\tSTOP RUN.\n"}, "PROG.cbl"))
    assert _texts(result) == [" STOP RUN."]  # tab -> col 9


# ---------------------------------------------------------------- COPY expansion


def test_copy_expansion_inserts_copybook_lines():
    files = {
        "MAIN.cbl": "       COPY COPYBOOK.\n       DISPLAY 'DONE'.\n",
        "COPYBOOK.cpy": "       01  COPY-FIELD  PIC X(10).\n       01  OTHER       PIC 9.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert result.ok
    assert _texts(result) == [
        "01  COPY-FIELD  PIC X(10).",
        "01  OTHER       PIC 9.",
        "DISPLAY 'DONE'.",
    ]


def test_copy_src_loc_points_to_copybook():
    files = {
        "MAIN.cbl": "       COPY COPYBOOK.\n",
        "COPYBOOK.cpy": "       01  COPY-FIELD  PIC X(10).\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    locs = _locs(result)
    assert locs[0].file == "COPYBOOK.cpy"
    assert locs[0].line == 1
    assert locs[0].col == 8


def test_copy_expansion_is_case_insensitive():
    files = {
        "MAIN.cbl": "       copy copybook.\n",
        "copybook.cpy": "       01  F  PIC X.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert result.ok
    assert _texts(result) == ["01  F  PIC X."]


def test_quoted_copybook_name():
    files = {
        "MAIN.cbl": "       COPY 'mycopy'.\n",
        "mycopy.cpy": "       01  F  PIC X.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert result.ok
    assert _texts(result) == ["01  F  PIC X."]


def test_nested_copy_expands_recursively():
    files = {
        "MAIN.cbl": "       COPY OUTER.\n",
        "OUTER.cpy": "       COPY INNER.\n       01  AFTER  PIC X.\n",
        "INNER.cpy": "       01  INNER-FLD  PIC 9.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert result.ok
    assert _texts(result) == [
        "01  INNER-FLD  PIC 9.",
        "01  AFTER  PIC X.",
    ]


# ---------------------------------------------------------------- errors


def test_missing_copybook_emits_cs1001_and_keeps_line():
    files = {
        "MAIN.cbl": "       COPY MISSING.\n       DISPLAY 'DONE'.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert not result.ok
    assert _texts(result) == ["COPY MISSING.", "DISPLAY 'DONE'."]
    errors = [d for d in result.diagnostics if d.severity == "error"]
    assert len(errors) == 1
    assert errors[0].code == CS1001
    assert errors[0].src.file == "MAIN.cbl"
    assert errors[0].src.line == 1
    assert errors[0].src.col == 8


def test_circular_copy_emits_cs1001():
    files = {
        "MAIN.cbl": "       COPY A.\n",
        "A.cpy": "       COPY B.\n",
        "B.cpy": "       COPY A.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert not result.ok
    errors = [d for d in result.diagnostics if d.severity == "error"]
    codes = {d.code for d in errors}
    assert CS1001 in codes
    # The original COPY lines are kept, not infinitely expanded.
    assert len(result.lines) == 1


def test_ok_false_when_error_diagnostics():
    files = {"MAIN.cbl": "       COPY NOPE.\n"}
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert not result.ok


def test_ok_true_when_no_errors():
    files = {"MAIN.cbl": "       DISPLAY 'HI'.\n"}
    result = preprocess(_bundle(files, "MAIN.cbl"))
    assert result.ok
    assert result.diagnostics == []


# ---------------------------------------------------------------- SrcLoc accuracy


def test_srcloc_maps_back_to_main_program():
    source = "       000010       DISPLAY 'A'.\n       000020       DISPLAY 'B'.\n"
    result = preprocess(_bundle({"PROG.cbl": source}, "PROG.cbl"))
    locs = _locs(result)
    assert locs[0] == SrcLoc(file="PROG.cbl", line=1, col=8)
    assert locs[1] == SrcLoc(file="PROG.cbl", line=2, col=8)


def test_srcloc_maps_copybook_lines_to_copybook():
    files = {
        "MAIN.cbl": "       COPY CB.\n",
        "CB.cpy": "       LINE-ONE.\n       LINE-TWO.\n",
    }
    result = preprocess(_bundle(files, "MAIN.cbl"))
    locs = _locs(result)
    assert locs[0] == SrcLoc(file="CB.cpy", line=1, col=8)
    assert locs[1] == SrcLoc(file="CB.cpy", line=2, col=8)


# ---------------------------------------------------------------- empty / missing main


def test_empty_main_produces_no_lines():
    result = preprocess(_bundle({"OTHER.cbl": "x"}, "MISSING.cbl"))
    assert result.ok
    assert result.lines == []


def test_empty_source_produces_no_lines():
    result = preprocess(_bundle({"MAIN.cbl": ""}, "MAIN.cbl"))
    assert result.ok
    assert result.lines == []


def test_source_format_free_directive_switches_to_free_format():
    src = ">>SOURCE FORMAT FREE\nIDENTIFICATION DIVISION.\n*> a comment\n\n  PROGRAM-ID. X. *> tail\n"
    result = preprocess(_bundle({"P.cbl": src}, "P.cbl"))
    assert result.ok
    assert _texts(result) == ["IDENTIFICATION DIVISION.", "  PROGRAM-ID. X. *> tail"]
    assert result.lines[0].src == SrcLoc(file="P.cbl", line=2, col=1)


def test_source_directive_variants_and_switch_back_to_fixed():
    src = "      >>source is free\nDISPLAY 'A'.\n>>SOURCE FORMAT IS FIXED\n000100 DISPLAY 'B'.\n"
    result = preprocess(_bundle({"P.cbl": src}, "P.cbl"))
    assert _texts(result) == ["DISPLAY 'A'.", "DISPLAY 'B'."]
    assert result.lines[1].src == SrcLoc(file="P.cbl", line=4, col=8)


def test_free_format_has_no_72_column_limit():
    long_line = "DISPLAY " + '"' + "X" * 80 + '".'
    result = preprocess(_bundle({"P.cbl": ">>SOURCE FREE\n" + long_line}, "P.cbl"))
    assert _texts(result) == [long_line]


def test_copybook_inherits_free_format():
    files = {"P.cbl": ">>SOURCE FREE\nCOPY BOOK.\n", "BOOK.cpy": "01 A PIC X.\n"}
    result = preprocess(_bundle(files, "P.cbl"))
    assert _texts(result) == ["01 A PIC X."]
    assert result.lines[0].src == SrcLoc(file="BOOK.cpy", line=1, col=1)


def test_source_directive_after_sequence_number():
    result = preprocess(_bundle({"P.cbl": "000100 >>SOURCE FREE\nDISPLAY 'A'.\n"}, "P.cbl"))
    assert _texts(result) == ["DISPLAY 'A'."]
