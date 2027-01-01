"""COBOL-IR: the compiler's output and the interpreter's input.

Shape: Program -> Paragraphs -> BasicBlocks -> (instrs + one terminator).
- Instructions never jump. Control flow lives only in terminators.
- Loops (PERFORM UNTIL/TIMES/VARYING, inline PERFORM) are LOWERED into blocks + Branch.
- Out-of-line PERFORM is the PerformCall instruction (call semantics, returns).
- End of a paragraph is ParaEnd: the interpreter decides "return from PERFORM"
  or "fall through to next paragraph" (COBOL semantics).
- ON SIZE ERROR: the arithmetic instr records a size-error flag; the block's
  terminator is Branch(cond=SizeError, ...).
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import Field

from .common import CONTRACTS_VERSION, DecimalStr, Diagnostic, Pic, SrcLoc, Strict, Usage

# ---------------------------------------------------------------- literals


class NumLit(Strict):
    kind: Literal["num"] = "num"
    value: DecimalStr


class StrLit(Strict):
    kind: Literal["str"] = "str"
    value: str
    all: bool = Field(default=False, description='ALL "lit": repeat to fill the receiver (v0.3.0)')


class FigLit(Strict):
    kind: Literal["fig"] = "fig"
    value: Literal["ZERO", "SPACE", "HIGH-VALUE", "LOW-VALUE", "QUOTE"]
    all: bool = False


Literal_ = Annotated[Union[NumLit, StrLit, FigLit], Field(discriminator="kind")]

# ---------------------------------------------------------------- data


class DataItem(Strict):
    """One entry in DATA DIVISION. Group items have pic=None and children."""

    id: str = Field(description="Unique stable id, e.g. 'f12'. Referenced everywhere else.")
    name: str
    level: int = Field(ge=1, le=88)
    parent: str | None = None
    children: list[str] = []
    offset: int = Field(ge=0, description="Byte offset in program storage.")
    length: int = Field(ge=1, description="Byte length of ONE occurrence.")
    usage: Usage = "DISPLAY"
    pic: Pic | None = None
    occurs: int | None = Field(default=None, ge=1)
    redefines: str | None = Field(default=None, description="id of redefined item")
    value: Literal_ | None = None
    section: Literal["WORKING-STORAGE", "LINKAGE", "FILE", "LOCAL-STORAGE"] = "WORKING-STORAGE"
    src: SrcLoc


class Condition88(Strict):
    id: str
    name: str
    field: str = Field(description="id of the conditional variable")
    values: list[Literal_] = []
    ranges: list[tuple[Literal_, Literal_]] = []
    src: SrcLoc


# ---------------------------------------------------------------- expressions


class Ref(Strict):
    kind: Literal["ref"] = "ref"
    field: str = Field(description="DataItem id")
    subscripts: list[Expr] = []
    refmod: tuple[Expr, Expr | None] | None = Field(
        default=None, description="Reference modification (start, length)"
    )


class LitExpr(Strict):
    kind: Literal["lit"] = "lit"
    value: Literal_


class BinOp(Strict):
    kind: Literal["bin"] = "bin"
    op: Literal["+", "-", "*", "/", "**"]
    left: Expr
    right: Expr


class Neg(Strict):
    kind: Literal["neg"] = "neg"
    operand: Expr


Expr = Annotated[Union[Ref, LitExpr, BinOp, Neg], Field(discriminator="kind")]

# ---------------------------------------------------------------- conditions


class Cmp(Strict):
    kind: Literal["cmp"] = "cmp"
    op: Literal["=", "<>", "<", "<=", ">", ">="]
    left: Expr
    right: Expr


class CondName(Strict):
    kind: Literal["cond88"] = "cond88"
    condition: str = Field(description="Condition88 id")


class ClassTest(Strict):
    kind: Literal["class"] = "class"
    operand: Expr
    test: Literal["NUMERIC", "ALPHABETIC", "POSITIVE", "NEGATIVE", "ZERO"]


class Logic(Strict):
    kind: Literal["and", "or"]
    operands: list[Cond] = Field(min_length=2)


class Not(Strict):
    kind: Literal["not"] = "not"
    operand: Cond


class SizeError(Strict):
    """True if the LAST arithmetic instr in this block raised a size error."""

    kind: Literal["size_error"] = "size_error"


Cond = Annotated[Union[Cmp, CondName, ClassTest, Logic, Not, SizeError], Field(discriminator="kind")]

# ---------------------------------------------------------------- instructions


class Move(Strict):
    op: Literal["MOVE"] = "MOVE"
    source: Expr
    targets: list[Ref] = Field(min_length=1)
    src: SrcLoc


class ArithTarget(Strict):
    ref: Ref
    rounded: bool = False


class Compute(Strict):
    """COMPUTE and the arithmetic verbs, all normalised to target := expr."""

    op: Literal["COMPUTE"] = "COMPUTE"
    verb: Literal["COMPUTE", "ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"] = "COMPUTE"
    targets: list[ArithTarget] = Field(min_length=1)
    expr: Expr
    remainder: Ref | None = None
    src: SrcLoc


class PerformCall(Strict):
    op: Literal["PERFORM_CALL"] = "PERFORM_CALL"
    para: str
    thru: str | None = None
    src: SrcLoc


class Display(Strict):
    op: Literal["DISPLAY"] = "DISPLAY"
    items: list[Expr]
    no_advancing: bool = False
    src: SrcLoc


class Accept(Strict):
    op: Literal["ACCEPT"] = "ACCEPT"
    target: Ref
    source: Literal["SYSIN", "DATE", "TIME", "DAY", "DAY-OF-WEEK"] = "SYSIN"
    src: SrcLoc


class SetTrue(Strict):
    op: Literal["SET_TRUE"] = "SET_TRUE"
    condition: str = Field(description="Condition88 id")
    src: SrcLoc


class Initialize(Strict):
    op: Literal["INITIALIZE"] = "INITIALIZE"
    targets: list[Ref]
    src: SrcLoc


class StringSource(Strict):
    value: Expr
    delimited_by: Expr | None = Field(default=None, description="None means DELIMITED BY SIZE")


class StringOp(Strict):
    op: Literal["STRING"] = "STRING"
    sources: list[StringSource] = Field(min_length=1)
    into: Ref
    pointer: Ref | None = None
    src: SrcLoc


class InspectOp(Strict):
    op: Literal["INSPECT"] = "INSPECT"
    target: Ref
    tally_counter: Ref | None = None
    tally_mode: Literal["ALL", "LEADING", "CHARACTERS"] | None = None
    tally_pattern: Expr | None = None
    replace_mode: Literal["ALL", "LEADING", "FIRST"] | None = None
    replace_from: Expr | None = None
    replace_to: Expr | None = None
    src: SrcLoc


class UnstringDelimiter(Strict):
    value: Expr
    all: bool = False


class UnstringOp(Strict):
    op: Literal["UNSTRING"] = "UNSTRING"
    source: Ref
    delimiters: list[UnstringDelimiter] = Field(min_length=1)
    targets: list[Ref] = Field(min_length=1)
    pointer: Ref | None = None
    tallying: Ref | None = None
    src: SrcLoc


Instr = Annotated[
    Union[Move, Compute, PerformCall, Display, Accept, SetTrue, Initialize, StringOp, InspectOp, UnstringOp],
    Field(discriminator="op"),
]

# ---------------------------------------------------------------- terminators


class Jump(Strict):
    op: Literal["JUMP"] = "JUMP"
    target: str = Field(description="BasicBlock id")
    src: SrcLoc | None = None


class Branch(Strict):
    op: Literal["BRANCH"] = "BRANCH"
    cond: Cond
    if_true: str
    if_false: str
    src: SrcLoc | None = None


class ParaEnd(Strict):
    op: Literal["PARA_END"] = "PARA_END"
    next_para: str | None = Field(default=None, description="Paragraph that follows textually (fall-through)")


class Stop(Strict):
    op: Literal["STOP"] = "STOP"
    kind: Literal["STOP RUN", "GOBACK", "EXIT PROGRAM"] = "STOP RUN"
    src: SrcLoc | None = None


Terminator = Annotated[Union[Jump, Branch, ParaEnd, Stop], Field(discriminator="op")]

# ---------------------------------------------------------------- program


class BasicBlock(Strict):
    id: str = Field(description="Unique within the program, e.g. 'MAIN-PARA.b0'")
    instrs: list[Instr] = []
    terminator: Terminator


class Paragraph(Strict):
    name: str
    section: str | None = None
    entry_block: str
    blocks: list[BasicBlock] = Field(min_length=1)
    src: SrcLoc


class Program(Strict):
    ir_version: str = CONTRACTS_VERSION
    program_id: str
    source_files: list[str]
    storage_size: int = Field(ge=0, description="Total bytes of WORKING-STORAGE")
    fields: list[DataItem]
    conditions: list[Condition88] = []
    paragraphs: list[Paragraph]
    entry_paragraph: str


class CompileResult(Strict):
    ok: bool
    program: Program | None = None
    diagnostics: list[Diagnostic] = []


for _m in (
    Ref,
    BinOp,
    Neg,
    Cmp,
    Logic,
    Not,
    ClassTest,
    Move,
    Compute,
    ArithTarget,
    Display,
    Accept,
    Initialize,
    Branch,
    BasicBlock,
    Paragraph,
    Program,
    CompileResult,
):
    _m.model_rebuild()
