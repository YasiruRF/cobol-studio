"""Tests for the lexer (C-02)."""

from pathlib import Path

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.common import SrcLoc
from cobolstudio.core.lexer import LexResult, TokenKind, tokenize
from cobolstudio.core.preprocess import preprocess

K = TokenKind
SAMPLES = Path(__file__).resolve().parents[3] / "samples"


def _lex(files: dict[str, str], main: str = "P.cbl") -> LexResult:
    return tokenize(preprocess(SourceBundle(files=files, main=main)).lines)


def _code(*lines: str) -> LexResult:
    return _lex({"P.cbl": "".join(f"       {line}\n" for line in lines)})


def _pairs(result: LexResult) -> list[tuple[TokenKind, str]]:
    return [(t.kind, t.value) for t in result.tokens]


def test_hello_sample_tokens_and_locations():
    source = (SAMPLES / "hello" / "HELLO.cbl").read_text()
    result = _lex({"HELLO.cbl": source}, "HELLO.cbl")
    assert result.ok
    pairs = _pairs(result)
    assert pairs[:6] == [
        (K.KEYWORD, "IDENTIFICATION"),
        (K.KEYWORD, "DIVISION"),
        (K.PERIOD, "."),
        (K.KEYWORD, "PROGRAM-ID"),
        (K.PERIOD, "."),
        (K.IDENT, "HELLO"),
    ]
    level = next(t for t in result.tokens if t.kind is K.LEVEL)
    assert (level.value, level.src) == ("01", SrcLoc(file="HELLO.cbl", line=5, col=8))
    assert (K.PIC, "9(2)") in pairs
    assert (K.STRING, "HELLO FROM COBOL STUDIO ") in pairs
    assert pairs[-1] == (K.EOF, "")


def test_data_entry_with_comp3_and_decimal_value():
    result = _code("01  WS-RATE  PIC S9(3)V9(4) COMP-3 VALUE 5.2500.")
    assert _pairs(result)[:-1] == [
        (K.LEVEL, "01"),
        (K.IDENT, "WS-RATE"),
        (K.KEYWORD, "PIC"),
        (K.PIC, "S9(3)V9(4)"),
        (K.KEYWORD, "COMP-3"),
        (K.KEYWORD, "VALUE"),
        (K.NUMBER, "5.2500"),
        (K.PERIOD, "."),
    ]


def test_pic_is_and_editing_period():
    result = _code("05 AMT PICTURE IS zz9.99.")
    assert _pairs(result)[:-1] == [
        (K.LEVEL, "05"),
        (K.IDENT, "AMT"),
        (K.KEYWORD, "PICTURE"),
        (K.KEYWORD, "IS"),
        (K.PIC, "ZZ9.99"),
        (K.PERIOD, "."),
    ]


def test_level_only_after_period():
    result = _code("PERFORM 3 TIMES.", "77 N PIC 9.")
    assert (K.NUMBER, "3") in _pairs(result)
    assert (K.LEVEL, "77") in _pairs(result)


def test_operators_signed_numbers_and_words_with_digits():
    result = _code("COMPUTE X ROUNDED = (A - -1.5) * B ** 2 / .5 + 1ST-VAL.")
    assert _pairs(result)[:-1] == [
        (K.KEYWORD, "COMPUTE"),
        (K.IDENT, "X"),
        (K.KEYWORD, "ROUNDED"),
        (K.OP, "="),
        (K.OP, "("),
        (K.IDENT, "A"),
        (K.OP, "-"),
        (K.NUMBER, "-1.5"),
        (K.OP, ")"),
        (K.OP, "*"),
        (K.IDENT, "B"),
        (K.OP, "**"),
        (K.NUMBER, "2"),
        (K.OP, "/"),
        (K.NUMBER, ".5"),
        (K.OP, "+"),
        (K.IDENT, "1ST-VAL"),
        (K.PERIOD, "."),
    ]


def test_unspaced_sign_binds_to_literal_like_gnucobol():
    # GnuCOBOL 3.1.2 rejects both as "unexpected Literal"; the parser will too.
    assert _pairs(_code("COMPUTE X = B -1."))[3:5] == [(K.IDENT, "B"), (K.NUMBER, "-1")]
    assert _pairs(_code("COMPUTE X = B+1."))[3:5] == [(K.IDENT, "B"), (K.NUMBER, "+1")]


def test_prefixed_literal_is_cs9001():
    result = _code('MOVE X"41" TO A.')
    assert [d.code for d in result.diagnostics] == ["CS9001"]
    assert result.diagnostics[0].src == SrcLoc(file="P.cbl", line=1, col=13)
    assert _pairs(result)[1:3] == [(K.STRING, "41"), (K.KEYWORD, "TO")]


def test_relational_ops_and_figuratives():
    result = _code("IF A >= ZERO AND B <= SPACES, MOVE HIGH-VALUES TO C.")
    pairs = _pairs(result)
    assert (K.OP, ">=") in pairs and (K.OP, "<=") in pairs
    assert (K.FIGURATIVE, "ZERO") in pairs
    assert (K.FIGURATIVE, "SPACES") in pairs
    assert (K.FIGURATIVE, "HIGH-VALUES") in pairs


def test_string_literals_with_doubled_quotes():
    result = _code('DISPLAY \'IT\'\'S\' "SAY ""HI""".')
    assert _pairs(result)[:3] == [
        (K.KEYWORD, "DISPLAY"),
        (K.STRING, "IT'S"),
        (K.STRING, 'SAY "HI"'),
    ]


def test_case_insensitive_words():
    assert _pairs(_code("move ws-a to Ws-B."))[:4] == [
        (K.KEYWORD, "MOVE"),
        (K.IDENT, "WS-A"),
        (K.KEYWORD, "TO"),
        (K.IDENT, "WS-B"),
    ]


def test_floating_comment_ignored():
    result = _code("STOP RUN. *> the end 'not a literal")
    assert result.ok
    assert _pairs(result) == [(K.KEYWORD, "STOP"), (K.KEYWORD, "RUN"), (K.PERIOD, "."), (K.EOF, "")]


def test_unterminated_literal_is_cs1002():
    result = _code("DISPLAY 'OOPS.")
    assert not result.ok
    diag = result.diagnostics[0]
    assert (diag.code, diag.src) == ("CS1002", SrcLoc(file="P.cbl", line=1, col=16))


def test_invalid_character_is_cs1003_and_lexing_continues():
    result = _code("MOVE A @ B.")
    assert [d.code for d in result.diagnostics] == ["CS1003"]
    assert result.diagnostics[0].src == SrcLoc(file="P.cbl", line=1, col=15)
    assert (K.IDENT, "B") in _pairs(result)


def test_copybook_tokens_map_to_copybook_location():
    files = {
        "MAIN.cbl": "       DATA DIVISION.\n       COPY REC.\n",
        "REC.cpy": "      * record\n       01  REC-ID  PIC 9(4).\n",
    }
    result = _lex(files, "MAIN.cbl")
    ident = next(t for t in result.tokens if t.value == "REC-ID")
    assert ident.src == SrcLoc(file="REC.cpy", line=2, col=12)


def test_empty_input_gives_only_eof():
    assert _pairs(tokenize([])) == [(K.EOF, "")]
