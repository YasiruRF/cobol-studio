"""Hand-written recursive-descent parser: lexer tokens -> AST (ProgramAst).

Grammar follows GnuCOBOL 3.1.2 (the oracle) for the subset in docs/plan.md 3.1:
- Expression precedence: unary +/- binds tightest (``- 2 ** 2`` = 4), then
  ``**`` (right-associative: ``2 ** 3 ** 2`` = 512), then ``* /``, then ``+ -``.
- Abbreviated relations: ``A > 1 AND < 5``, ``A = 1 OR 3``, ``A NOT = 1 AND 2``.
- A period ends every open IF / EVALUATE; an inline PERFORM must end with
  END-PERFORM.
- Statements may come before the first paragraph name.

Never raises. Syntax errors are CS2001 (CS2002 for a missing END-PERFORM);
the parser skips to the next period and goes on. Unsupported constructs are
CS9001.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, NoReturn, cast

from cobolstudio.contracts.common import Diagnostic, SrcLoc, Usage
from cobolstudio.contracts.ir import FigLit, Literal_, NumLit, StrLit
from cobolstudio.core import ast
from cobolstudio.core.layout import DataEntry, Section
from cobolstudio.core.lexer import Token, TokenKind

K = TokenKind

_USAGES: Final[dict[str, Usage]] = {
    "DISPLAY": "DISPLAY",
    "COMP": "COMP",
    "COMPUTATIONAL": "COMP",
    "COMP-4": "COMP",
    "COMPUTATIONAL-4": "COMP",
    "BINARY": "COMP",
    "COMP-3": "COMP-3",
    "COMPUTATIONAL-3": "COMP-3",
    "PACKED-DECIMAL": "COMP-3",
}

_FIGURATIVES: Final[dict[str, Literal["ZERO", "SPACE", "HIGH-VALUE", "LOW-VALUE", "QUOTE"]]] = {
    "ZERO": "ZERO",
    "ZEROS": "ZERO",
    "ZEROES": "ZERO",
    "SPACE": "SPACE",
    "SPACES": "SPACE",
    "HIGH-VALUE": "HIGH-VALUE",
    "HIGH-VALUES": "HIGH-VALUE",
    "LOW-VALUE": "LOW-VALUE",
    "LOW-VALUES": "LOW-VALUE",
    "QUOTE": "QUOTE",
    "QUOTES": "QUOTE",
}

_SUPPORTED_VERBS: Final = frozenset(
    [
        "MOVE",
        "COMPUTE",
        "ADD",
        "SUBTRACT",
        "MULTIPLY",
        "DIVIDE",
        "IF",
        "EVALUATE",
        "PERFORM",
        "DISPLAY",
        "ACCEPT",
        "SET",
        "INITIALIZE",
        "STOP",
        "GOBACK",
        "CONTINUE",
        "EXIT",
        "STRING",
        "INSPECT",
        "UNSTRING",
    ]
)

_UNSUPPORTED_VERBS: Final = frozenset(
    [
        "ALTER",
        "CALL",
        "CANCEL",
        "CLOSE",
        "DELETE",
        "ENTRY",
        "EXEC",
        "GO",
        "MERGE",
        "NEXT",
        "OPEN",
        "READ",
        "RELEASE",
        "RETURN",
        "REWRITE",
        "SEARCH",
        "SORT",
        "START",
        "WRITE",
    ]
)

_VERBS: Final = _SUPPORTED_VERBS | _UNSUPPORTED_VERBS

# Reserved words the lexer reports as IDENT: never data names.
_RESERVED_IDENTS: Final = _VERBS | frozenset(["CORR", "CORRESPONDING", "PROGRAM", "PARAGRAPH"])


def _is_data_name(token: Token) -> bool:
    return (
        token.kind is K.IDENT and token.value not in _RESERVED_IDENTS and not token.value.startswith("END-")
    )


_CLASS_TESTS: Final = frozenset(["NUMERIC", "ALPHABETIC", "POSITIVE", "NEGATIVE"])
_NEGATED: Final[dict[ast.RelOp, ast.RelOp]] = {
    "=": "<>",
    "<>": "=",
    "<": ">=",
    ">=": "<",
    ">": "<=",
    "<=": ">",
}


@dataclass(frozen=True)
class ParseResult:
    program: ast.ProgramAst | None
    diagnostics: list[Diagnostic]

    @property
    def ok(self) -> bool:
        return self.program is not None and not any(d.severity == "error" for d in self.diagnostics)


class _SyntaxError(Exception):
    """Abort the current sentence; the diagnostic is already recorded."""


def parse(tokens: list[Token]) -> ParseResult:
    """Parse a token stream (ending in EOF) into a ProgramAst. Never raises."""
    if not tokens or tokens[-1].kind is not K.EOF:
        # peek() relies on a final EOF; tokenize() always adds one.
        eof_src = tokens[-1].src if tokens else SrcLoc(file="", line=1)
        tokens = [*tokens, Token(K.EOF, "", eof_src)]
    parser = _Parser(tokens)
    program = parser.program()
    return ParseResult(program=program, diagnostics=parser.diagnostics)


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.diagnostics: list[Diagnostic] = []
        self._relation: tuple[ast.Expr, ast.RelOp] | None = None

    # ------------------------------------------------------------ token helpers

    def peek(self, ahead: int = 0) -> Token:
        return self.tokens[min(self.pos + ahead, len(self.tokens) - 1)]

    def advance(self) -> Token:
        token = self.peek()
        if token.kind is not K.EOF:
            self.pos += 1
        return token

    def is_word(self, *values: str, ahead: int = 0) -> bool:
        token = self.peek(ahead)
        return token.kind in (K.KEYWORD, K.IDENT, K.FIGURATIVE) and token.value in values

    def is_op(self, *values: str, ahead: int = 0) -> bool:
        token = self.peek(ahead)
        return token.kind is K.OP and token.value in values

    def accept(self, *values: str) -> Token | None:
        if self.is_word(*values) or self.is_op(*values):
            return self.advance()
        return None

    def expect(self, *values: str) -> Token:
        token = self.accept(*values)
        if token is None:
            self.fail(f"expected {' or '.join(values)}")
        return token

    def expect_period(self) -> None:
        if self.peek().kind is not K.PERIOD:
            self.fail("expected '.'")
        self.advance()

    def expect_kind(self, kind: TokenKind, what: str) -> Token:
        if self.peek().kind is not kind:
            self.fail(f"expected {what}")
        return self.advance()

    def error(self, code: str, message: str, src: SrcLoc, hint: str | None = None) -> None:
        self.diagnostics.append(Diagnostic(code=code, severity="error", message=message, src=src, hint=hint))

    def fail(self, message: str, code: str = "CS2001") -> NoReturn:
        token = self.peek()
        found = "end of program" if token.kind is K.EOF else repr(token.value)
        self.error(code, f"{message}, found {found}", token.src)
        raise _SyntaxError

    def unsupported(self, what: str, src: SrcLoc) -> NoReturn:
        self.error("CS9001", f"unsupported: {what}", src)
        raise _SyntaxError

    def sync(self) -> None:
        """Skip past the next period (or to EOF) after an error."""
        while self.peek().kind not in (K.PERIOD, K.EOF):
            self.advance()
        if self.peek().kind is K.PERIOD:
            self.advance()

    def at_division(self, name: str) -> bool:
        return self.is_word(name) and self.is_word("DIVISION", ahead=1)

    # ------------------------------------------------------------ program

    def program(self) -> ast.ProgramAst | None:
        start = self.peek().src
        try:
            self.expect("IDENTIFICATION")
            self.expect("DIVISION")
            self.expect_period()
            self.expect("PROGRAM-ID")
            self.expect_period()
            if self.peek().kind not in (K.IDENT, K.STRING):
                self.fail("expected program name")
            name_token = self.advance()
            self.accept_period()
        except _SyntaxError:
            return None
        program_id = name_token.value.upper()

        # IDENTIFICATION paragraphs (AUTHOR...) and ENVIRONMENT DIVISION are skipped.
        while self.peek().kind is not K.EOF and not (
            self.at_division("DATA") or self.at_division("PROCEDURE")
        ):
            self.advance()

        data: list[DataEntry] = []
        if self.at_division("DATA"):
            data = self.data_division()

        paragraphs: list[ast.Paragraph] = []
        if self.at_division("PROCEDURE"):
            paragraphs = self.procedure_division()
        elif self.peek().kind is not K.EOF:
            self.error("CS2001", "expected PROCEDURE DIVISION", self.peek().src)
        return ast.ProgramAst(
            program_id=program_id, data=tuple(data), paragraphs=tuple(paragraphs), src=start
        )

    def accept_period(self) -> None:
        if self.peek().kind is K.PERIOD:
            self.advance()

    # ------------------------------------------------------------ data division

    def data_division(self) -> list[DataEntry]:
        self.advance()  # DATA
        self.advance()  # DIVISION
        entries: list[DataEntry] = []
        try:
            self.expect_period()
        except _SyntaxError:
            self.sync()
        section: Section | None = None
        while self.peek().kind is not K.EOF and not self.at_division("PROCEDURE"):
            token = self.peek()
            try:
                if self.is_word("SECTION", ahead=1):
                    section = self.section_header()
                elif token.kind is K.LEVEL:
                    if section is None:
                        self.fail("expected WORKING-STORAGE SECTION")
                    entries.append(self.data_entry(cast(Section, section)))
                else:
                    self.fail("expected a level number")
            except _SyntaxError:
                self.sync()
        return entries

    def section_header(self) -> Section | None:
        token = self.advance()
        self.advance()  # SECTION
        self.expect_period()
        if token.value in ("WORKING-STORAGE", "LINKAGE"):
            return cast(Section, token.value)
        self.error("CS9001", f"unsupported: {token.value} SECTION", token.src)
        # Skip the section's entries.
        while self.peek().kind is not K.EOF and not (
            self.is_word("SECTION", ahead=1) or self.at_division("PROCEDURE")
        ):
            self.advance()
        return None

    def data_entry(self, section: Section) -> DataEntry:
        level_token = self.advance()
        level = int(level_token.value)
        name = "FILLER"
        if self.peek().kind is K.IDENT or self.is_word("FILLER"):
            name = self.advance().value

        pic: str | None = None
        usage: Usage | None = None
        occurs: int | None = None
        redefines: str | None = None
        value: Literal_ | None = None
        values: list[Literal_] = []
        ranges: list[tuple[Literal_, Literal_]] = []

        while self.peek().kind not in (K.PERIOD, K.EOF):
            token = self.peek()
            if self.accept("PIC", "PICTURE"):
                self.accept("IS")
                pic = self.expect_kind(K.PIC, "a PICTURE string").value
            elif self.accept("USAGE"):
                self.accept("IS")
                usage = self.usage_word()
            elif token.kind in (K.KEYWORD, K.IDENT) and token.value in _USAGES:
                usage = self.usage_word()
            elif self.accept("OCCURS"):
                count = self.expect_kind(K.NUMBER, "an integer")
                if not count.value.isdigit():
                    self.fail("OCCURS count must be a positive integer")
                occurs = int(count.value)
                self.accept("TIMES")
                if self.is_word("INDEXED", "DEPENDING", "ASCENDING", "DESCENDING", "KEY"):
                    self.unsupported(f"OCCURS ... {self.peek().value}", self.peek().src)
            elif self.accept("REDEFINES"):
                redefines = self.expect_kind(K.IDENT, "a data name").value
            elif self.accept("VALUE", "VALUES"):
                self.accept("IS", "ARE")
                if level == 88:
                    while self.peek().kind in (K.NUMBER, K.STRING, K.FIGURATIVE) or self.is_word("ALL"):
                        low = self.literal()
                        if self.accept("THRU", "THROUGH"):
                            ranges.append((low, self.literal()))
                        else:
                            values.append(low)
                else:
                    value = self.literal()
            elif self.is_word(
                "SIGN", "SYNC", "SYNCHRONIZED", "JUSTIFIED", "JUST", "BLANK", "RENAMES", "EXTERNAL", "GLOBAL"
            ):
                self.unsupported(f"{token.value} clause", token.src)
            else:
                self.fail("expected a data description clause")
        self.expect_period()
        return DataEntry(
            level=level,
            name=name,
            src=level_token.src,
            pic=pic,
            usage=usage,
            occurs=occurs,
            redefines=redefines,
            value=value,
            values=tuple(values),
            ranges=tuple(ranges),
            section=section,
        )

    def usage_word(self) -> Usage:
        token = self.peek()
        if token.value in _USAGES:
            self.advance()
            return _USAGES[token.value]
        if token.kind in (K.KEYWORD, K.IDENT):
            self.unsupported(f"USAGE {token.value}", token.src)
        self.fail("expected a USAGE")

    def literal(self) -> Literal_:
        token = self.peek()
        if self.accept("ALL"):
            fig = self.peek()
            if fig.kind is K.FIGURATIVE and fig.value in _FIGURATIVES:
                self.advance()
                return FigLit(value=_FIGURATIVES[fig.value], all=True)
            if fig.kind is K.STRING:
                self.advance()
                return StrLit(value=fig.value, all=True)
            self.unsupported("ALL literal", token.src)
        if token.kind is K.NUMBER:
            self.advance()
            return NumLit(value=token.value)
        if token.kind is K.STRING:
            self.advance()
            return StrLit(value=token.value)
        if token.kind is K.FIGURATIVE:
            if token.value not in _FIGURATIVES:
                self.unsupported(token.value, token.src)
            self.advance()
            return FigLit(value=_FIGURATIVES[token.value])
        self.fail("expected a literal")

    # ------------------------------------------------------------ procedure division

    def procedure_division(self) -> list[ast.Paragraph]:
        self.advance()  # PROCEDURE
        self.advance()  # DIVISION
        try:
            if self.accept("USING"):
                while self.peek().kind is K.IDENT:
                    self.advance()
            self.expect_period()
        except _SyntaxError:
            self.sync()

        paragraphs: list[ast.Paragraph] = []
        section: str | None = None
        name: str | None = None
        name_src = self.peek().src
        body: list[ast.Stmt] = []

        def close() -> None:
            if name is not None or body:
                paragraphs.append(ast.Paragraph(name=name, section=section, body=tuple(body), src=name_src))

        while self.peek().kind is not K.EOF:
            token = self.peek()
            if self.is_word("END") and self.is_word("PROGRAM", ahead=1):
                break
            if token.kind in (K.IDENT, K.NUMBER, K.LEVEL) and self.is_word("SECTION", ahead=1):
                close()
                section, name, name_src, body = token.value, None, token.src, []
                self.advance()
                self.advance()
                self.sync_period()
                continue
            if token.kind in (K.IDENT, K.NUMBER, K.LEVEL) and self.peek(1).kind is K.PERIOD:
                close()
                name, name_src, body = token.value, token.src, []
                self.advance()
                self.advance()
                continue
            try:
                body.extend(self.statements())
                if self.peek().kind is not K.PERIOD:
                    self.fail("expected a statement or '.'")
                self.advance()
            except _SyntaxError:
                self.sync()
        close()
        return paragraphs

    def sync_period(self) -> None:
        if self.peek().kind is K.PERIOD:
            self.advance()
        else:
            self.error("CS2001", "expected '.' after section header", self.peek().src)

    # ------------------------------------------------------------ statements

    def at_verb(self) -> bool:
        token = self.peek()
        return token.kind in (K.KEYWORD, K.IDENT) and token.value in _VERBS

    def statements(self) -> tuple[ast.Stmt, ...]:
        """Statements up to (not including) a period, scope terminator or non-verb."""
        result: list[ast.Stmt] = []
        while self.at_verb():
            result.append(self.statement())
        return tuple(result)

    def statement(self) -> ast.Stmt:
        token = self.advance()
        src = token.src
        verb = token.value
        if verb in _UNSUPPORTED_VERBS:
            self.unsupported("NEXT SENTENCE" if verb == "NEXT" else f"{verb} statement", src)
        if verb == "MOVE":
            corresponding = self.accept("CORRESPONDING", "CORR") is not None
            source = self.name() if corresponding else self.operand()
            self.expect("TO")
            return ast.Move(source=source, targets=self.names(), src=src, corresponding=corresponding)
        if verb == "COMPUTE":
            return self.compute(src)
        if verb in ("ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"):
            return self.arithmetic(cast(Literal["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"], verb), src)
        if verb == "IF":
            return self.if_(src)
        if verb == "EVALUATE":
            return self.evaluate(src)
        if verb == "PERFORM":
            return self.perform(src)
        if verb == "DISPLAY":
            return self.display(src)
        if verb == "ACCEPT":
            return self.accept_stmt(src)
        if verb == "SET":
            names = self.names()
            if not (self.accept("TO") and self.accept("TRUE")):
                self.unsupported("SET other than SET condition TO TRUE", src)
            return ast.SetTrue(names=names, src=src)
        if verb == "INITIALIZE":
            targets = self.names()
            if self.is_word("REPLACING", "WITH", "ALL", "TO", "THEN"):
                self.unsupported(f"INITIALIZE ... {self.peek().value}", self.peek().src)
            return ast.Initialize(targets=targets, src=src)
        if verb == "STOP":
            self.expect("RUN")
            return ast.Stop(kind="STOP RUN", src=src)
        if verb == "GOBACK":
            return ast.Stop(kind="GOBACK", src=src)
        if verb == "CONTINUE":
            return ast.Continue(src=src)
        if verb == "STRING":
            return self.string_stmt(src)
        if verb == "UNSTRING":
            return self.unstring_stmt(src)
        if verb == "INSPECT":
            return self.inspect_stmt(src)
        # EXIT
        if self.accept("PROGRAM"):
            return ast.Stop(kind="EXIT PROGRAM", src=src)
        if self.accept("PARAGRAPH"):
            return ast.Exit(src=src, kind="PARAGRAPH")
        if self.is_word("SECTION", "PERFORM"):
            self.unsupported(f"EXIT {self.peek().value}", src)
        return ast.Exit(src=src)

    def string_stmt(self, src: SrcLoc) -> ast.StringStmt:
        sources: list[ast.StringSource] = []
        while self.at_operand() and not self.is_word("DELIMITED", "INTO", "END-STRING"):
            batch: list[ast.Expr] = []
            while self.at_operand() and not self.is_word("DELIMITED", "INTO", "END-STRING"):
                batch.append(self.operand())
            if self.accept("DELIMITED"):
                self.accept("BY")
                if self.accept("SIZE"):
                    delim: ast.Expr | None = None
                else:
                    delim = self.operand()
            else:
                delim = None
            for item in batch:
                sources.append(ast.StringSource(value=item, delimited_by=delim))
        if not sources:
            self.fail("expected at least one source item in STRING")
        self.expect("INTO")
        into = self.name()
        pointer: ast.Name | None = None
        if self.accept("WITH"):
            self.expect("POINTER")
            pointer = self.name()
        elif self.accept("POINTER"):
            pointer = self.name()
        self.accept("END-STRING")
        return ast.StringStmt(sources=tuple(sources), into=into, src=src, pointer=pointer)

    def unstring_stmt(self, src: SrcLoc) -> ast.UnstringStmt:
        source = self.name()
        delimiters: list[ast.UnstringDelimiter] = []
        if self.accept("DELIMITED"):
            self.accept("BY")
            while True:
                is_all = self.accept("ALL") is not None
                delim = self.operand()
                delimiters.append(ast.UnstringDelimiter(value=delim, all=is_all))
                if not self.accept("OR"):
                    break
        if not delimiters:
            self.unsupported("UNSTRING without DELIMITED BY", src)
        self.expect("INTO")
        targets: list[ast.Name] = []
        while _is_data_name(self.peek()) and not self.is_word("POINTER", "TALLYING"):
            targets.append(self.name())
            if self.is_word("COUNT", "DELIMITER"):
                self.unsupported("UNSTRING COUNT IN / DELIMITER IN", src)
        if not targets:
            self.fail("expected at least one target after INTO")
        pointer: ast.Name | None = None
        tallying: ast.Name | None = None
        while True:
            if pointer is None and self.is_word("WITH", "POINTER"):
                self.accept("WITH")
                self.expect("POINTER")
                pointer = self.name()
            elif tallying is None and self.accept("TALLYING"):
                self.accept("IN")
                tallying = self.name()
            else:
                break
        self.accept("END-UNSTRING")
        return ast.UnstringStmt(
            source=source,
            delimiters=tuple(delimiters),
            targets=tuple(targets),
            src=src,
            pointer=pointer,
            tallying=tallying,
        )

    def inspect_stmt(self, src: SrcLoc) -> ast.InspectStmt:
        target = self.name()
        tally_counter: ast.Name | None = None
        tally_mode: Literal["ALL", "LEADING", "CHARACTERS"] | None = None
        tally_pattern: ast.Expr | None = None
        replace_mode: Literal["ALL", "LEADING", "FIRST"] | None = None
        replace_from: ast.Expr | None = None
        replace_to: ast.Expr | None = None
        if self.accept("TALLYING"):
            tally_counter = self.name()
            self.expect("FOR")
            if self.accept("CHARACTERS"):
                tally_mode = "CHARACTERS"
            elif self.accept("ALL"):
                tally_mode = "ALL"
                tally_pattern = self.operand()
            elif self.accept("LEADING"):
                tally_mode = "LEADING"
                tally_pattern = self.operand()
            else:
                self.fail("expected ALL, LEADING, or CHARACTERS after FOR")
        if self.accept("REPLACING"):
            if self.accept("ALL"):
                replace_mode = "ALL"
            elif self.accept("LEADING"):
                replace_mode = "LEADING"
            elif self.accept("FIRST"):
                replace_mode = "FIRST"
            else:
                self.fail("expected ALL, LEADING, or FIRST after REPLACING")
            replace_from = self.operand()
            self.expect("BY")
            replace_to = self.operand()
        if tally_counter is None and replace_mode is None:
            self.unsupported("INSPECT without TALLYING or REPLACING", src)
        return ast.InspectStmt(
            target=target,
            src=src,
            tally_counter=tally_counter,
            tally_mode=tally_mode,
            tally_pattern=tally_pattern,
            replace_mode=replace_mode,
            replace_from=replace_from,
            replace_to=replace_to,
        )

    def compute(self, src: SrcLoc) -> ast.Compute:
        targets = self.arith_targets()
        if not self.accept("=", "EQUAL"):
            self.fail("expected '='")
        expr = self.expr()
        on_error, not_on_error = self.size_error()
        self.accept("END-COMPUTE")
        return ast.Compute(
            targets=targets,
            expr=expr,
            src=src,
            on_size_error=on_error,
            not_on_size_error=not_on_error,
        )

    def arithmetic(
        self, verb: Literal["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"], src: SrcLoc
    ) -> ast.Arithmetic:
        if self.is_word("CORRESPONDING", "CORR"):
            self.unsupported(f"{verb} CORRESPONDING", src)
        operands: list[ast.Expr] = [self.operand()]
        if verb in ("ADD", "SUBTRACT"):
            while self.at_operand():
                operands.append(self.operand())
        allowed = {"ADD": ("TO",), "SUBTRACT": ("FROM",), "MULTIPLY": ("BY",), "DIVIDE": ("INTO", "BY")}[verb]
        prep_token = self.accept(*allowed)
        preposition = cast(
            Literal["TO", "FROM", "BY", "INTO"] | None, prep_token.value if prep_token else None
        )
        if preposition is None and verb != "ADD":
            self.fail(f"expected {' or '.join(allowed)}")

        second = self.arith_targets() if preposition else ()
        giving: tuple[ast.ArithTarget, ...] = ()
        if self.accept("GIVING"):
            giving = self.arith_targets()
        elif preposition is None or (verb == "DIVIDE" and preposition == "BY"):
            self.fail("expected GIVING")
        remainder: ast.Name | None = None
        if verb == "DIVIDE" and self.accept("REMAINDER"):
            if not giving:
                self.fail("REMAINDER requires GIVING")
            remainder = self.name()
        on_error, not_on_error = self.size_error()
        self.accept(f"END-{verb}")
        return ast.Arithmetic(
            verb=verb,
            operands=tuple(operands),
            preposition=preposition,
            second=second,
            giving=giving,
            src=src,
            remainder=remainder,
            on_size_error=on_error,
            not_on_size_error=not_on_error,
        )

    def arith_targets(self) -> tuple[ast.ArithTarget, ...]:
        targets: list[ast.ArithTarget] = []
        while self.at_operand():
            target = self.operand()
            targets.append(ast.ArithTarget(target=target, rounded=self.accept("ROUNDED") is not None))
        if not targets:
            self.fail("expected a data name")
        return tuple(targets)

    def size_error(self) -> tuple[tuple[ast.Stmt, ...] | None, tuple[ast.Stmt, ...] | None]:
        on_error: tuple[ast.Stmt, ...] | None = None
        not_on_error: tuple[ast.Stmt, ...] | None = None
        if self.is_word("SIZE") or (self.is_word("ON") and self.is_word("SIZE", ahead=1)):
            self.accept("ON")
            self.expect("SIZE")
            self.expect("ERROR")
            on_error = self.statements()
        if self.is_word("NOT") and (self.is_word("SIZE", ahead=1) or self.is_word("ON", ahead=1)):
            self.advance()
            self.accept("ON")
            self.expect("SIZE")
            self.expect("ERROR")
            not_on_error = self.statements()
        return on_error, not_on_error

    def if_(self, src: SrcLoc) -> ast.If:
        cond = self.condition()
        self.accept("THEN")
        if self.is_word("NEXT"):
            self.unsupported("NEXT SENTENCE", self.peek().src)
        then = self.statements()
        else_: tuple[ast.Stmt, ...] = ()
        if self.accept("ELSE"):
            if self.is_word("NEXT"):
                self.unsupported("NEXT SENTENCE", self.peek().src)
            else_ = self.statements()
        self.accept("END-IF")
        return ast.If(cond=cond, then=then, else_=else_, src=src)

    def evaluate(self, src: SrcLoc) -> ast.Evaluate:
        subjects: list[ast.Expr | ast.Cond | bool] = [self.eval_subject()]
        while self.accept("ALSO"):
            subjects.append(self.eval_subject())

        whens: list[ast.When] = []
        other: tuple[ast.Stmt, ...] | None = None
        while self.is_word("WHEN"):
            when_src = self.advance().src
            if self.accept("OTHER"):
                other = self.statements()
                break
            alternatives = [self.when_objects(subjects)]
            while self.is_word("WHEN") and not self.is_word("OTHER", ahead=1):
                self.advance()
                alternatives.append(self.when_objects(subjects))
            whens.append(ast.When(alternatives=tuple(alternatives), body=self.statements(), src=when_src))
        if not whens and other is None:
            self.fail("expected WHEN")
        self.accept("END-EVALUATE")
        return ast.Evaluate(subjects=tuple(subjects), whens=tuple(whens), other=other, src=src)

    def eval_subject(self) -> ast.Expr | ast.Cond | bool:
        if self.accept("TRUE"):
            return True
        if self.accept("FALSE"):
            return False
        self._relation = None
        left = self.expr()
        subject: ast.Expr | ast.Cond = self.relation_tail(left) if self.at_relation_tail() else left
        self._relation = None
        return subject

    def when_objects(self, subjects: list[ast.Expr | ast.Cond | bool]) -> tuple[ast.WhenObject, ...]:
        objects = [self.when_object(subjects[0])]
        for subject in subjects[1:]:
            self.expect("ALSO")
            objects.append(self.when_object(subject))
        return tuple(objects)

    def when_object(self, subject: ast.Expr | ast.Cond | bool) -> ast.WhenObject:
        if self.accept("ANY"):
            return ast.WhenAny()
        if self.accept("TRUE"):
            return ast.WhenBool(value=True)
        if self.accept("FALSE"):
            return ast.WhenBool(value=False)
        if isinstance(subject, bool) or _is_cond(subject):
            # condition() parses NOT itself, so NOT binds tighter than AND/OR (#29).
            return ast.WhenCond(cond=self.condition())
        negated = self.accept("NOT") is not None
        value = self.expr()
        thru = self.expr() if self.accept("THRU", "THROUGH") else None
        return ast.WhenValue(value=value, thru=thru, negated=negated)

    def perform(self, src: SrcLoc) -> ast.Perform:
        token = self.peek()
        out_of_line = _is_data_name(token) and not self.is_word("TIMES", ahead=1)
        if out_of_line:
            para = self.advance().value
            thru = (
                self.expect_kind(K.IDENT, "a paragraph name").value
                if self.accept("THRU", "THROUGH")
                else None
            )
            return ast.Perform(src=src, para=para, thru=thru, loop=self.perform_loop())
        loop = self.perform_loop()
        body = self.statements()
        if not self.accept("END-PERFORM"):
            self.error("CS2002", "PERFORM statement not terminated by END-PERFORM", src)
            raise _SyntaxError
        return ast.Perform(src=src, body=body, loop=loop)

    def perform_loop(self) -> ast.Times | ast.Until | ast.Varying | None:
        test_after = False
        if self.is_word("WITH", "TEST"):
            self.accept("WITH")
            self.expect("TEST")
            test_after = self.expect("BEFORE", "AFTER").value == "AFTER"
            if not self.is_word("UNTIL", "VARYING"):
                self.fail("expected UNTIL or VARYING")
        if self.accept("UNTIL"):
            return ast.Until(cond=self.condition(), test_after=test_after)
        if self.accept("VARYING"):
            var = self.name()
            self.expect("FROM")
            from_ = self.expr()
            self.expect("BY")
            by = self.expr()
            self.expect("UNTIL")
            until = self.condition()
            after: list[ast.VaryingAfter] = []
            while self.accept("AFTER"):
                a_var = self.name()
                self.expect("FROM")
                a_from = self.expr()
                self.expect("BY")
                a_by = self.expr()
                self.expect("UNTIL")
                a_until = self.condition()
                after.append(ast.VaryingAfter(var=a_var, from_=a_from, by=a_by, until=a_until))
            return ast.Varying(
                var=var, from_=from_, by=by, until=until, test_after=test_after, after=tuple(after)
            )
        if self.at_operand() and self.is_word("TIMES", ahead=1):
            count = self.operand()
            self.advance()  # TIMES
            return ast.Times(count=count)
        return None

    def display(self, src: SrcLoc) -> ast.Display:
        items: list[ast.Expr] = []
        while self.at_operand():
            items.append(self.operand())
        if not items:
            self.fail("expected an item to DISPLAY")
        upon = self.expect_kind(K.IDENT, "a device name").value if self.accept("UPON") else None
        no_advancing = False
        if self.is_word("WITH", "NO"):
            self.accept("WITH")
            self.expect("NO")
            self.expect("ADVANCING")
            no_advancing = True
        self.accept("END-DISPLAY")
        return ast.Display(items=tuple(items), src=src, upon=upon, no_advancing=no_advancing)

    def accept_stmt(self, src: SrcLoc) -> ast.Accept:
        target = self.name()
        source: Literal["SYSIN", "DATE", "TIME", "DAY", "DAY-OF-WEEK"] = "SYSIN"
        if self.accept("FROM"):
            token = self.advance()
            if token.value not in ("DATE", "TIME", "DAY", "DAY-OF-WEEK"):
                self.unsupported(f"ACCEPT FROM {token.value}", token.src)
            source = cast(Literal["DATE", "TIME", "DAY", "DAY-OF-WEEK"], token.value)
            if self.is_word("YYYYMMDD", "YYYYDDD"):
                self.unsupported(f"ACCEPT FROM {token.value} {self.peek().value}", self.peek().src)
        self.accept("END-ACCEPT")
        return ast.Accept(target=target, src=src, source=source)

    # ------------------------------------------------------------ names and operands

    def names(self) -> tuple[ast.Name, ...]:
        result = [self.name()]
        while _is_data_name(self.peek()):
            result.append(self.name())
        return tuple(result)

    def name(self) -> ast.Name:
        if not _is_data_name(self.peek()):
            self.fail("expected a data name")
        token = self.advance()
        qualifiers: list[str] = []
        while self.is_word("OF", "IN"):
            self.advance()
            qualifiers.append(self.expect_kind(K.IDENT, "a qualifier").value)
        subscripts: tuple[ast.Expr, ...] = ()
        refmod: tuple[ast.Expr, ast.Expr | None] | None = None
        if self.is_op("("):
            subscripts, refmod = self.parens()
            if refmod is None and self.is_op("("):
                extra, refmod = self.parens()
                if refmod is None or extra:
                    self.fail("expected reference modification")
        return ast.Name(
            name=token.value,
            src=token.src,
            qualifiers=tuple(qualifiers),
            subscripts=subscripts,
            refmod=refmod,
        )

    def parens(self) -> tuple[tuple[ast.Expr, ...], tuple[ast.Expr, ast.Expr | None] | None]:
        """``(sub sub ...)`` or ``(start : [length])``."""
        self.advance()  # (
        first = self.expr()
        if self.accept(":"):
            length = None if self.is_op(")") else self.expr()
            self.expect(")")
            return (), (first, length)
        subscripts = [first]
        while not self.is_op(")"):
            if self.peek().kind in (K.PERIOD, K.EOF):
                self.fail("expected ')'")
            subscripts.append(self.expr())
        self.advance()  # )
        return tuple(subscripts), None

    def at_operand(self) -> bool:
        token = self.peek()
        return _is_data_name(token) or token.kind in (K.NUMBER, K.STRING, K.FIGURATIVE) or self.is_word("ALL")

    def operand(self) -> ast.Expr:
        """An identifier or a literal (no arithmetic)."""
        token = self.peek()
        if _is_data_name(token):
            return self.name()
        return ast.Lit(value=self.literal(), src=token.src)

    # ------------------------------------------------------------ expressions

    def expr(self) -> ast.Expr:
        left = self.term()
        while self.is_op("+", "-"):
            op = self.advance()
            left = ast.BinOp(op=cast(Literal["+", "-"], op.value), left=left, right=self.term(), src=op.src)
        return left

    def term(self) -> ast.Expr:
        left = self.power()
        while self.is_op("*", "/"):
            op = self.advance()
            left = ast.BinOp(op=cast(Literal["*", "/"], op.value), left=left, right=self.power(), src=op.src)
        return left

    def power(self) -> ast.Expr:
        base = self.unary()
        if self.is_op("**"):
            op = self.advance()
            return ast.BinOp(op="**", left=base, right=self.power(), src=op.src)
        return base

    def unary(self) -> ast.Expr:
        if self.is_op("+", "-"):
            op = self.advance()
            operand = self.unary()
            return ast.Neg(operand=operand, src=op.src) if op.value == "-" else operand
        if self.is_op("("):
            self.advance()
            inner = self.expr()
            self.expect(")")
            return inner
        if self.at_operand():
            return self.operand()
        self.fail("expected an expression")

    # ------------------------------------------------------------ conditions

    def condition(self) -> ast.Cond:
        saved = self._relation
        self._relation = None
        try:
            return self.or_cond()
        finally:
            self._relation = saved

    def or_cond(self) -> ast.Cond:
        operands = [self.and_cond()]
        while self.accept("OR"):
            operands.append(self.and_cond())
        return operands[0] if len(operands) == 1 else ast.Logic(op="OR", operands=tuple(operands))

    def and_cond(self) -> ast.Cond:
        operands = [self.not_cond()]
        while self.accept("AND"):
            operands.append(self.not_cond())
        return operands[0] if len(operands) == 1 else ast.Logic(op="AND", operands=tuple(operands))

    def not_cond(self) -> ast.Cond:
        if self.is_word("NOT"):
            if self._relation is not None and self.at_relop(ahead=1):
                # Abbreviated "... AND NOT = 2": NOT belongs to the operator.
                return self.abbreviated()
            self.advance()
            return ast.NotCond(operand=self.not_cond())
        return self.primary_cond()

    def primary_cond(self) -> ast.Cond:
        if self._relation is not None and self.at_relop():
            return self.abbreviated()
        if self.is_op("("):
            saved_pos, saved_diags, saved_rel = self.pos, len(self.diagnostics), self._relation
            try:
                self.advance()
                inner = self.or_cond()
                if (
                    self.is_op(")")
                    and not self.at_relation_tail(ahead=1)
                    and not self.is_op("+", "-", "*", "/", "**", ahead=1)
                ):
                    self.advance()
                    return inner
            except _SyntaxError:
                pass
            # Not a parenthesised condition: re-read it as an arithmetic expression.
            self.pos, self._relation = saved_pos, saved_rel
            del self.diagnostics[saved_diags:]
        left = self.expr()
        if self.at_relation_tail():
            return self.relation_tail(left)
        if self._relation is not None:
            subject, op = self._relation
            bare = isinstance(left, ast.Name) and not left.subscripts and left.refmod is None
            return ast.Compare(op=op, left=subject, right=left, src=_src(left), abbreviated=bare)
        if isinstance(left, ast.Name):
            return ast.CondRef(name=left)
        self.fail("expected a condition")

    def abbreviated(self) -> ast.Compare:
        assert self._relation is not None
        subject, _ = self._relation
        negated = self.accept("NOT") is not None
        op = self.relop()
        if negated:
            op = _NEGATED[op]
        right = self.expr()
        self._relation = (subject, op)
        return ast.Compare(op=op, left=subject, right=right, src=_src(right))

    def at_relation_tail(self, ahead: int = 0) -> bool:
        i = ahead
        if self.is_word("IS", ahead=i):
            i += 1
        if self.is_word("NOT", ahead=i):
            i += 1
        return self.at_relop(ahead=i) or self.is_word(*_CLASS_TESTS, "ZERO", "ZEROS", "ZEROES", ahead=i)

    def relation_tail(self, left: ast.Expr) -> ast.Cond:
        self.accept("IS")
        negated = self.accept("NOT") is not None
        if self.at_relop():
            op = self.relop()
            if negated:
                op = _NEGATED[op]
            right = self.expr()
            self._relation = (left, op)
            return ast.Compare(op=op, left=left, right=right, src=_src(left))
        token = self.advance()
        test = "ZERO" if token.value in ("ZERO", "ZEROS", "ZEROES") else token.value
        cond: ast.Cond = ast.ClassCond(
            operand=left,
            test=cast(Literal["NUMERIC", "ALPHABETIC", "POSITIVE", "NEGATIVE", "ZERO"], test),
            src=token.src,
        )
        return ast.NotCond(operand=cond) if negated else cond

    def at_relop(self, ahead: int = 0) -> bool:
        return self.is_op("=", "<>", "<", ">", "<=", ">=", ahead=ahead) or self.is_word(
            "EQUAL", "GREATER", "LESS", ahead=ahead
        )

    def relop(self) -> ast.RelOp:
        token = self.advance()
        if token.kind is K.OP:
            return cast(ast.RelOp, token.value)
        if token.value == "EQUAL":
            self.accept("TO")
            return "="
        self.accept("THAN")
        if self.is_word("OR") and self.is_word("EQUAL", ahead=1):
            self.advance()
            self.advance()
            self.accept("TO")
            return ">=" if token.value == "GREATER" else "<="
        return ">" if token.value == "GREATER" else "<"


def _is_cond(node: object) -> bool:
    return isinstance(node, (ast.Compare, ast.ClassCond, ast.CondRef, ast.Logic, ast.NotCond))


def _src(expr: ast.Expr) -> SrcLoc:
    return expr.src
