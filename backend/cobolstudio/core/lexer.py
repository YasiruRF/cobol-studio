"""Lexer: preprocessed COBOL lines -> tokens, each with an original SrcLoc.

Input is ``preprocess()`` output (code area only, COPY already expanded).
Token values are normalised so the parser can compare them directly:
words are upper-cased (COBOL is case-insensitive), string literals are
unquoted with doubled quotes collapsed, numbers keep their written form.

Diagnostics:
- CS1002 unterminated alphanumeric literal
- CS1003 invalid character
- CS9001 unsupported prefixed literal (X"..", N"..", ...)

Owner: Lead. Tokens are internal to core; they feed the parser (C-04).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from cobolstudio.contracts.common import Diagnostic, SrcLoc
from cobolstudio.core.preprocess import ProcessedLine


class TokenKind(StrEnum):
    KEYWORD = "KEYWORD"
    IDENT = "IDENT"
    NUMBER = "NUMBER"
    STRING = "STRING"
    FIGURATIVE = "FIGURATIVE"
    LEVEL = "LEVEL"
    PIC = "PIC"
    OP = "OP"
    PERIOD = "PERIOD"
    EOF = "EOF"


@dataclass(frozen=True)
class Token:
    kind: TokenKind
    value: str
    src: SrcLoc


@dataclass(frozen=True)
class LexResult:
    tokens: list[Token]
    """Tokens in order, always ending with one EOF token."""

    diagnostics: list[Diagnostic]

    @property
    def ok(self) -> bool:
        return not any(d.severity == "error" for d in self.diagnostics)


KEYWORDS: Final = frozenset(
    [
        "ACCEPT",
        "ADD",
        "ADVANCING",
        "AFTER",
        "ALL",
        "ALPHABETIC",
        "ALPHANUMERIC",
        "ALSO",
        "AND",
        "ANY",
        "AUTHOR",
        "BEFORE",
        "BINARY",
        "BY",
        "CALL",
        "COMP",
        "COMP-3",
        "COMPUTATIONAL",
        "COMPUTATIONAL-3",
        "COMPUTE",
        "CONFIGURATION",
        "CONTINUE",
        "COPY",
        "DATA",
        "DATE",
        "DAY",
        "DISPLAY",
        "DIVIDE",
        "DIVISION",
        "DOWN",
        "ELSE",
        "END",
        "END-ADD",
        "END-COMPUTE",
        "END-DIVIDE",
        "END-EVALUATE",
        "END-IF",
        "END-MULTIPLY",
        "END-PERFORM",
        "END-SUBTRACT",
        "ENVIRONMENT",
        "EQUAL",
        "ERROR",
        "EVALUATE",
        "EXIT",
        "FALSE",
        "FILLER",
        "FROM",
        "GIVING",
        "GO",
        "GOBACK",
        "GREATER",
        "IDENTIFICATION",
        "IF",
        "IN",
        "INDEXED",
        "INITIALIZE",
        "INPUT-OUTPUT",
        "INTO",
        "IS",
        "LESS",
        "LINKAGE",
        "MOVE",
        "MULTIPLY",
        "NEGATIVE",
        "NEXT",
        "NO",
        "NOT",
        "NUMERIC",
        "OBJECT-COMPUTER",
        "OCCURS",
        "OF",
        "ON",
        "OR",
        "OTHER",
        "PERFORM",
        "PIC",
        "PICTURE",
        "POSITIVE",
        "PROCEDURE",
        "PROGRAM-ID",
        "REDEFINES",
        "REMAINDER",
        "REPLACING",
        "ROUNDED",
        "RUN",
        "SECTION",
        "SENTENCE",
        "SET",
        "SIZE",
        "SOURCE-COMPUTER",
        "STOP",
        "SUBTRACT",
        "TEST",
        "THAN",
        "THEN",
        "THROUGH",
        "THRU",
        "TIME",
        "TIMES",
        "TO",
        "TRUE",
        "UNTIL",
        "UP",
        "UPON",
        "USAGE",
        "USING",
        "VALUE",
        "VALUES",
        "VARYING",
        "WHEN",
        "WITH",
        "WORKING-STORAGE",
    ]
)

FIGURATIVES: Final = frozenset(
    [
        "ZERO",
        "ZEROS",
        "ZEROES",
        "SPACE",
        "SPACES",
        "HIGH-VALUE",
        "HIGH-VALUES",
        "LOW-VALUE",
        "LOW-VALUES",
        "QUOTE",
        "QUOTES",
        "NULL",
        "NULLS",
    ]
)

LEVELS: Final = frozenset([*range(1, 50), 66, 77, 88])

# Literal prefixes (hex, national, null-terminated, boolean...): not in the subset.
_LITERAL_PREFIXES: Final = frozenset(["X", "N", "Z", "B", "H", "NX", "BX", "NC", "U"])

# Number: optional sign, then digits with an optional fraction, or ".5".
# It must not run into a word char, so "1ST-PARA" lexes as a word.
# A sign always binds to the digits, even after an operand: "B -1" and "B+1"
# lex as IDENT NUMBER, which GnuCOBOL 3.1.2 also rejects ("unexpected Literal").
_NUMBER = re.compile(r"[+-]?(?:\d*\.\d+|\d+)(?![A-Za-z0-9_-])")
# COBOL word: letters/digits/underscore/hyphen, never ending in a hyphen.
_WORD = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9_-]*[A-Za-z0-9_])?")
_OP = re.compile(r"\*\*|<>|>=|<=|[-+*/=<>():&]")
_NON_SPACE = re.compile(r"\S+")
# Separators: blanks, plus comma / semicolon (treated as blanks).
_SKIP = " \t,;"


def tokenize(lines: list[ProcessedLine]) -> LexResult:
    """Tokenise preprocessed lines. Never raises; problems become diagnostics."""
    tokens: list[Token] = []
    diagnostics: list[Diagnostic] = []
    expect_pic = False

    for line in lines:
        text = line.text
        i = 0
        while i < len(text):
            ch = text[i]
            loc = SrcLoc(file=line.src.file, line=line.src.line, col=line.src.col + i)

            if ch in _SKIP:
                i += 1
                continue
            if text.startswith("*>", i):  # floating comment to end of line
                break

            if expect_pic:
                chunk = _NON_SPACE.match(text, i)
                assert chunk is not None  # i is on a non-blank char
                word = chunk.group()
                if word.upper() == "IS":
                    tokens.append(Token(TokenKind.KEYWORD, "IS", loc))
                    i = chunk.end()
                    continue
                # A trailing period ends the entry; inner periods are PIC chars.
                pic = word[:-1] if word.endswith(".") else word
                tokens.append(Token(TokenKind.PIC, pic.upper(), loc))
                if pic != word:
                    end_loc = loc.model_copy(update={"col": loc.col + len(pic)})
                    tokens.append(Token(TokenKind.PERIOD, ".", end_loc))
                expect_pic = False
                i = chunk.end()
                continue

            if ch in ('"', "'"):
                value, i, closed = _string(text, i)
                if not closed:
                    diagnostics.append(
                        Diagnostic(
                            code="CS1002",
                            severity="error",
                            message="unterminated literal",
                            src=loc,
                            hint=f"close the literal with {ch}",
                        )
                    )
                tokens.append(Token(TokenKind.STRING, value, loc))
                continue

            number = _NUMBER.match(text, i)
            if number is not None:
                value = number.group()
                prev = tokens[-1].kind if tokens else None
                is_level = (
                    value.isdigit()
                    and len(value) <= 2
                    and int(value) in LEVELS
                    and prev in (None, TokenKind.PERIOD)
                )
                kind = TokenKind.LEVEL if is_level else TokenKind.NUMBER
                tokens.append(Token(kind, value, loc))
                i = number.end()
                continue

            word_match = _WORD.match(text, i)
            if word_match is not None:
                word = word_match.group().upper()
                end = word_match.end()
                if word in _LITERAL_PREFIXES and text[end : end + 1] in ('"', "'"):
                    # X"41", N"..", Z"..": valid GnuCOBOL, outside the MVP subset.
                    value, i, _ = _string(text, end)
                    diagnostics.append(
                        Diagnostic(
                            code="CS9001",
                            severity="error",
                            message=f"unsupported: {word}-prefixed literal",
                            src=loc,
                        )
                    )
                    tokens.append(Token(TokenKind.STRING, value, loc))
                    continue
                if word in FIGURATIVES:
                    kind = TokenKind.FIGURATIVE
                elif word in KEYWORDS:
                    kind = TokenKind.KEYWORD
                else:
                    kind = TokenKind.IDENT
                tokens.append(Token(kind, word, loc))
                expect_pic = word in ("PIC", "PICTURE")
                i = word_match.end()
                continue

            op = _OP.match(text, i)
            if op is not None:
                tokens.append(Token(TokenKind.OP, op.group(), loc))
                i = op.end()
                continue

            if ch == ".":
                tokens.append(Token(TokenKind.PERIOD, ".", loc))
                i += 1
                continue

            diagnostics.append(
                Diagnostic(
                    code="CS1003",
                    severity="error",
                    message=f"invalid character {ch!r}",
                    src=loc,
                )
            )
            i += 1

    eof_src = lines[-1].src if lines else SrcLoc(file="", line=1)
    tokens.append(Token(TokenKind.EOF, "", eof_src))
    return LexResult(tokens=tokens, diagnostics=diagnostics)


def _string(text: str, start: int) -> tuple[str, int, bool]:
    """Read a literal opening at ``start``. Returns (value, next_index, closed)."""
    quote = text[start]
    parts: list[str] = []
    i = start + 1
    while i < len(text):
        if text[i] == quote:
            if text.startswith(quote * 2, i):  # doubled quote = one literal quote
                parts.append(quote)
                i += 2
                continue
            return "".join(parts), i + 1, True
        parts.append(text[i])
        i += 1
    return "".join(parts), i, False
