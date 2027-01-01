"""AST for the COBOL subset. Internal to core: the parser builds it, semantic
analysis (C-05) resolves names, lowering (C-06) turns it into contracts IR.

Names are unresolved here (``Name``); data entries reuse ``layout.DataEntry``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union

from cobolstudio.contracts.common import SrcLoc
from cobolstudio.contracts.ir import Literal_
from cobolstudio.core.layout import DataEntry

# ---------------------------------------------------------------- expressions


@dataclass(frozen=True)
class Name:
    """A data or condition name: ``X OF Y (I, J) (S:L)``."""

    name: str
    src: SrcLoc
    qualifiers: tuple[str, ...] = ()
    subscripts: tuple[Expr, ...] = ()
    refmod: tuple[Expr, Expr | None] | None = None


@dataclass(frozen=True)
class Lit:
    value: Literal_
    src: SrcLoc


@dataclass(frozen=True)
class BinOp:
    op: Literal["+", "-", "*", "/", "**"]
    left: Expr
    right: Expr
    src: SrcLoc


@dataclass(frozen=True)
class Neg:
    operand: Expr
    src: SrcLoc


Expr = Union[Name, Lit, BinOp, Neg]

# ---------------------------------------------------------------- conditions

RelOp = Literal["=", "<>", "<", "<=", ">", ">="]


@dataclass(frozen=True)
class Compare:
    op: RelOp
    left: Expr
    right: Expr
    src: SrcLoc
    abbreviated: bool = False
    """True for the object of an abbreviated relation (``A = 1 OR B``).
    If ``right`` is a bare Name that resolves to an 88-level, GnuCOBOL reads it
    as a condition name instead: semantic analysis must rewrite it."""


@dataclass(frozen=True)
class ClassCond:
    operand: Expr
    test: Literal["NUMERIC", "ALPHABETIC", "POSITIVE", "NEGATIVE", "ZERO"]
    src: SrcLoc


@dataclass(frozen=True)
class CondRef:
    """A bare name used as a condition (should resolve to an 88-level)."""

    name: Name


@dataclass(frozen=True)
class Logic:
    op: Literal["AND", "OR"]
    operands: tuple[Cond, ...]


@dataclass(frozen=True)
class NotCond:
    operand: Cond


Cond = Union[Compare, ClassCond, CondRef, Logic, NotCond]

# ---------------------------------------------------------------- statements


@dataclass(frozen=True)
class ArithTarget:
    target: Expr
    rounded: bool = False


@dataclass(frozen=True)
class Move:
    source: Expr
    targets: tuple[Name, ...]
    src: SrcLoc
    corresponding: bool = False


@dataclass(frozen=True)
class Compute:
    targets: tuple[ArithTarget, ...]
    expr: Expr
    src: SrcLoc
    on_size_error: tuple[Stmt, ...] | None = None
    not_on_size_error: tuple[Stmt, ...] | None = None


@dataclass(frozen=True)
class Arithmetic:
    """ADD / SUBTRACT / MULTIPLY / DIVIDE.

    ``operands`` come before the preposition (TO / FROM / BY / INTO), ``second``
    after it. Without GIVING, ``second`` are the receiving fields; with GIVING
    they are operands and ``giving`` receives the result.
    """

    verb: Literal["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"]
    operands: tuple[Expr, ...]
    preposition: Literal["TO", "FROM", "BY", "INTO"] | None
    second: tuple[ArithTarget, ...]
    giving: tuple[ArithTarget, ...]
    src: SrcLoc
    remainder: Name | None = None
    on_size_error: tuple[Stmt, ...] | None = None
    not_on_size_error: tuple[Stmt, ...] | None = None


@dataclass(frozen=True)
class If:
    cond: Cond
    then: tuple[Stmt, ...]
    else_: tuple[Stmt, ...]
    src: SrcLoc


@dataclass(frozen=True)
class WhenAny:
    pass


@dataclass(frozen=True)
class WhenValue:
    value: Expr
    thru: Expr | None = None
    negated: bool = False


@dataclass(frozen=True)
class WhenCond:
    cond: Cond
    negated: bool = False


@dataclass(frozen=True)
class WhenBool:
    value: bool


WhenObject = Union[WhenAny, WhenValue, WhenCond, WhenBool]


@dataclass(frozen=True)
class When:
    alternatives: tuple[tuple[WhenObject, ...], ...]
    """Each stacked WHEN is one alternative; ALSO gives one object per subject."""
    body: tuple[Stmt, ...]
    src: SrcLoc


@dataclass(frozen=True)
class Evaluate:
    subjects: tuple[Expr | Cond | bool, ...]
    """An Expr, a condition, or True/False for EVALUATE TRUE/FALSE."""
    whens: tuple[When, ...]
    other: tuple[Stmt, ...] | None
    src: SrcLoc


@dataclass(frozen=True)
class Times:
    count: Expr


@dataclass(frozen=True)
class Until:
    cond: Cond
    test_after: bool = False


@dataclass(frozen=True)
class VaryingAfter:
    var: Name
    from_: Expr
    by: Expr
    until: Cond


@dataclass(frozen=True)
class Varying:
    var: Name
    from_: Expr
    by: Expr
    until: Cond
    test_after: bool = False
    after: tuple[VaryingAfter, ...] = ()


@dataclass(frozen=True)
class Perform:
    """Out-of-line (``para`` set) or inline (``body`` set) PERFORM."""

    src: SrcLoc
    para: str | None = None
    thru: str | None = None
    body: tuple[Stmt, ...] | None = None
    loop: Times | Until | Varying | None = None


@dataclass(frozen=True)
class Display:
    items: tuple[Expr, ...]
    src: SrcLoc
    upon: str | None = None
    no_advancing: bool = False


@dataclass(frozen=True)
class Accept:
    target: Name
    src: SrcLoc
    source: Literal["SYSIN", "DATE", "TIME", "DAY", "DAY-OF-WEEK"] = "SYSIN"


@dataclass(frozen=True)
class SetTrue:
    names: tuple[Name, ...]
    src: SrcLoc


@dataclass(frozen=True)
class Initialize:
    targets: tuple[Name, ...]
    src: SrcLoc


@dataclass(frozen=True)
class Stop:
    kind: Literal["STOP RUN", "GOBACK", "EXIT PROGRAM"]
    src: SrcLoc


@dataclass(frozen=True)
class Continue:
    src: SrcLoc


@dataclass(frozen=True)
class Exit:
    """EXIT (no-op marker) or EXIT PARAGRAPH (jump to paragraph end)."""

    src: SrcLoc
    kind: Literal["EXIT", "PARAGRAPH"] = "EXIT"


@dataclass(frozen=True)
class StringSource:
    value: Expr
    delimited_by: Expr | None = None


@dataclass(frozen=True)
class StringStmt:
    sources: tuple[StringSource, ...]
    into: Name
    src: SrcLoc
    pointer: Name | None = None


@dataclass(frozen=True)
class InspectStmt:
    target: Name
    src: SrcLoc
    tally_counter: Name | None = None
    tally_mode: Literal["ALL", "LEADING", "CHARACTERS"] | None = None
    tally_pattern: Expr | None = None
    replace_mode: Literal["ALL", "LEADING", "FIRST"] | None = None
    replace_from: Expr | None = None
    replace_to: Expr | None = None


@dataclass(frozen=True)
class UnstringDelimiter:
    value: Expr
    all: bool = False


@dataclass(frozen=True)
class UnstringStmt:
    source: Name
    delimiters: tuple[UnstringDelimiter, ...]
    targets: tuple[Name, ...]
    src: SrcLoc
    pointer: Name | None = None
    tallying: Name | None = None


Stmt = Union[
    Move,
    Compute,
    Arithmetic,
    If,
    Evaluate,
    Perform,
    Display,
    Accept,
    SetTrue,
    Initialize,
    Stop,
    Continue,
    Exit,
    StringStmt,
    InspectStmt,
    UnstringStmt,
]

# ---------------------------------------------------------------- program


@dataclass(frozen=True)
class Paragraph:
    name: str | None
    """None for statements written before the first paragraph name."""
    section: str | None
    body: tuple[Stmt, ...]
    src: SrcLoc


@dataclass(frozen=True)
class ProgramAst:
    program_id: str
    data: tuple[DataEntry, ...]
    paragraphs: tuple[Paragraph, ...]
    src: SrcLoc
