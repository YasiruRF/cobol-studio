"""IR lowering: checked AST (C-05) -> contracts.ir.Program.

Every paragraph becomes basic blocks; control flow lives only in terminators.
Conventions the interpreter (C-07) relies on (also in docs/contracts.md):

- ``Compute.verb``: "COMPUTE" means each target = expr. ADD / SUBTRACT /
  MULTIPLY / DIVIDE without GIVING mean each target = target OP expr
  (``ADD A B TO C D`` -> verb ADD, expr A + B, targets C, D). GIVING forms are
  lowered to verb COMPUTE with the whole expression, except DIVIDE ...
  REMAINDER: verb DIVIDE, expr ``dividend / divisor``, targets = quotient, and
  the remainder is computed from that division.
- ``PERFORM n TIMES`` counts with a hidden 77-level field ``$TIMES-k``
  (PIC S9(9) COMP) appended after program storage. The count is read once
  at entry; zero or negative runs no iterations (GnuCOBOL 3.1.2).
- VARYING: set, test, body, increment. WITH TEST AFTER: set, body, test,
  increment (GnuCOBOL 3.1.2).
- Statements before the first paragraph form the paragraph ``$ENTRY``;
  statements right after a SECTION header form a paragraph named after the
  section; paragraph names used in more than one section become
  ``P1 OF A-SEC``.
- ``storage_size`` covers every item, LINKAGE included (no CALL support, so
  LINKAGE items are zero-filled program storage).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Final, Literal

from cobolstudio.contracts.common import Diagnostic, Pic, SrcLoc
from cobolstudio.contracts.ir import (
    Accept,
    ArithTarget,
    BasicBlock,
    BinOp,
    Branch,
    ClassTest,
    Cmp,
    Compute,
    Cond,
    CondName,
    DataItem,
    Display,
    Expr,
    Initialize,
    InspectOp,
    Instr,
    Jump,
    LitExpr,
    Logic,
    Move,
    Neg,
    Not,
    NumLit,
    ParaEnd,
    Paragraph,
    PerformCall,
    Program,
    Ref,
    SetTrue,
    SizeError,
    Stop,
    StringOp,
    StringSource,
    Terminator,
    UnstringDelimiter,
    UnstringOp,
)
from cobolstudio.core import ast
from cobolstudio.core.semantic import SemanticResult

ENTRY_PARAGRAPH = "$ENTRY"
_COUNTER_PIC = Pic(raw="S9(9)", category="NUMERIC", digits=9, signed=True)
_COUNTER_LENGTH = 4  # S9(9) COMP: GnuCOBOL binary-size 1-2-4-8

# Sentinels for EVALUATE objects that are always / never true.
_TRUE: Final = "TRUE"
_FALSE: Final = "FALSE"
_EXPR_TYPES: Final = (ast.Name, ast.Lit, ast.BinOp, ast.Neg)


@dataclass(frozen=True)
class LowerResult:
    program: Program
    diagnostics: list[Diagnostic]


def lower(checked: SemanticResult, source_files: list[str]) -> LowerResult:
    """Lower a semantically valid program to IR. Never raises."""
    return _Lowerer(checked, source_files).program()


@dataclass
class _Block:
    id: str
    instrs: list[Instr] = field(default_factory=list)
    terminator: Terminator | None = None


class _Lowerer:
    def __init__(self, checked: SemanticResult, source_files: list[str]) -> None:
        self.checked = checked
        self.symbols = checked.symbols
        self.source_files = source_files
        self.diagnostics: list[Diagnostic] = []
        self.fields: list[DataItem] = list(checked.layout.items)
        self.storage_end = max((f.offset + f.length * (f.occurs or 1) for f in self.fields), default=0)
        # Name by position: Symbols holds the pre-rewrite paragraph objects,
        # checked.program the rewritten ones; both are in source order.
        ir_names = _paragraph_names(checked.program.paragraphs)
        self.names: dict[int, str] = {}
        for paras in (checked.program.paragraphs, checked.symbols.paragraphs):
            self.names.update({id(p): ir_names[i] for i, p in enumerate(paras)})
        self.section: str | None = None
        self.para_name = ""
        self.blocks: list[_Block] = []
        self.cur: _Block | None = None
        self._para_exit: _Block | None = None

    # ------------------------------------------------------------ program

    def program(self) -> LowerResult:
        paragraphs = list(self.checked.program.paragraphs) or [
            ast.Paragraph(name=None, section=None, body=(), src=self.checked.program.src)
        ]
        ir_paragraphs: list[Paragraph] = []
        for index, para in enumerate(paragraphs):
            name = self.names.get(id(para), ENTRY_PARAGRAPH)
            next_para = self.names.get(id(paragraphs[index + 1])) if index + 1 < len(paragraphs) else None
            ir_paragraphs.append(self.paragraph(para, name, next_para))

        program = Program(
            program_id=self.checked.program.program_id,
            source_files=self.source_files,
            storage_size=self.storage_end,
            fields=self.fields,
            conditions=list(self.checked.layout.conditions),
            paragraphs=ir_paragraphs,
            entry_paragraph=ir_paragraphs[0].name,
        )
        return LowerResult(program=program, diagnostics=self.diagnostics)

    def paragraph(self, para: ast.Paragraph, name: str, next_para: str | None) -> Paragraph:
        self.section, self.para_name, self.blocks, self.cur = para.section, name, [], None
        self._para_exit = None
        entry = self.new_block()
        self.start(entry)
        self.stmts(para.body)
        if self._para_exit is not None:
            if self.cur is not None:
                self.jump(self._para_exit)
            self.start(self._para_exit)
        if self.cur is not None:
            self.terminate(ParaEnd(next_para=next_para))
        blocks = [
            BasicBlock(id=b.id, instrs=b.instrs, terminator=b.terminator or ParaEnd(next_para=next_para))
            for b in self.blocks
        ]
        return Paragraph(name=name, section=para.section, entry_block=entry.id, blocks=blocks, src=para.src)

    # ------------------------------------------------------------ blocks

    def new_block(self) -> _Block:
        block = _Block(id=f"{self.para_name}.b{len(self.blocks)}")
        self.blocks.append(block)
        return block

    def start(self, block: _Block) -> None:
        self.cur = block

    def emit(self, instr: Instr) -> None:
        if self.cur is None:  # code after STOP RUN: unreachable, but kept
            self.start(self.new_block())
        assert self.cur is not None
        self.cur.instrs.append(instr)

    def terminate(self, terminator: Terminator) -> None:
        if self.cur is None:
            self.start(self.new_block())
        assert self.cur is not None
        self.cur.terminator = terminator
        self.cur = None

    def jump(self, target: _Block, src: SrcLoc | None = None) -> None:
        self.terminate(Jump(target=target.id, src=src))

    def branch(self, cond: Cond, if_true: _Block, if_false: _Block, src: SrcLoc) -> None:
        self.terminate(Branch(cond=cond, if_true=if_true.id, if_false=if_false.id, src=src))

    # ------------------------------------------------------------ statements

    def stmts(self, stmts: tuple[ast.Stmt, ...]) -> None:
        for stmt in stmts:
            self.stmt(stmt)

    def stmt(self, stmt: ast.Stmt) -> None:
        if isinstance(stmt, ast.Move):
            if stmt.corresponding:
                self.move_corresponding(stmt)
            else:
                self.emit(
                    Move(
                        source=self.expr(stmt.source),
                        targets=[self.ref(t) for t in stmt.targets],
                        src=stmt.src,
                    )
                )
        elif isinstance(stmt, ast.Compute):
            targets = [self.target(t) for t in stmt.targets]
            self.emit(Compute(verb="COMPUTE", targets=targets, expr=self.expr(stmt.expr), src=stmt.src))
            self.size_error(stmt.on_size_error, stmt.not_on_size_error, stmt.src)
        elif isinstance(stmt, ast.Arithmetic):
            self.emit(self.arithmetic(stmt))
            self.size_error(stmt.on_size_error, stmt.not_on_size_error, stmt.src)
        elif isinstance(stmt, ast.If):
            self.if_(stmt)
        elif isinstance(stmt, ast.Evaluate):
            self.evaluate(stmt)
        elif isinstance(stmt, ast.Perform):
            self.perform(stmt)
        elif isinstance(stmt, ast.Display):
            if stmt.upon is not None and stmt.upon.upper() not in ("CONSOLE", "SYSOUT"):
                self.unsupported(f"DISPLAY UPON {stmt.upon.upper()}", stmt.src)
            items = [self.expr(i) for i in stmt.items]
            self.emit(Display(items=items, no_advancing=stmt.no_advancing, src=stmt.src))
        elif isinstance(stmt, ast.Accept):
            self.emit(Accept(target=self.ref(stmt.target), source=stmt.source, src=stmt.src))
        elif isinstance(stmt, ast.SetTrue):
            for name in stmt.names:
                cond = self.condition_name(name)
                if isinstance(cond, CondName):
                    self.emit(SetTrue(condition=cond.condition, src=stmt.src))
        elif isinstance(stmt, ast.Initialize):
            self.emit(Initialize(targets=[self.ref(t) for t in stmt.targets], src=stmt.src))
        elif isinstance(stmt, ast.StringStmt):
            self.emit(
                StringOp(
                    sources=[
                        StringSource(
                            value=self.expr(s.value),
                            delimited_by=self.expr(s.delimited_by) if s.delimited_by is not None else None,
                        )
                        for s in stmt.sources
                    ],
                    into=self.ref(stmt.into),
                    pointer=self.ref(stmt.pointer) if stmt.pointer is not None else None,
                    src=stmt.src,
                )
            )
        elif isinstance(stmt, ast.InspectStmt):
            self.emit(
                InspectOp(
                    target=self.ref(stmt.target),
                    tally_counter=self.ref(stmt.tally_counter) if stmt.tally_counter is not None else None,
                    tally_mode=stmt.tally_mode,
                    tally_pattern=self.expr(stmt.tally_pattern) if stmt.tally_pattern is not None else None,
                    replace_mode=stmt.replace_mode,
                    replace_from=self.expr(stmt.replace_from) if stmt.replace_from is not None else None,
                    replace_to=self.expr(stmt.replace_to) if stmt.replace_to is not None else None,
                    src=stmt.src,
                )
            )
        elif isinstance(stmt, ast.UnstringStmt):
            self.emit(
                UnstringOp(
                    source=self.ref(stmt.source),
                    delimiters=[
                        UnstringDelimiter(value=self.expr(d.value), all=d.all) for d in stmt.delimiters
                    ],
                    targets=[self.ref(t) for t in stmt.targets],
                    pointer=self.ref(stmt.pointer) if stmt.pointer is not None else None,
                    tallying=self.ref(stmt.tallying) if stmt.tallying is not None else None,
                    src=stmt.src,
                )
            )
        elif isinstance(stmt, ast.Stop):
            self.terminate(Stop(kind=stmt.kind, src=stmt.src))
        elif isinstance(stmt, ast.Exit) and stmt.kind == "PARAGRAPH":
            if self._para_exit is None:
                self._para_exit = self.new_block()
            self.jump(self._para_exit, src=stmt.src)
        # CONTINUE and plain EXIT lower to nothing.

    def move_corresponding(self, stmt: ast.Move) -> None:
        if not isinstance(stmt.source, ast.Name):
            return
        src_group = self.symbols.resolve(stmt.source)
        if src_group is None:
            return
        children_by_parent: dict[str, list[DataItem]] = {}
        for f in self.fields:
            if f.parent is not None:
                children_by_parent.setdefault(f.parent, []).append(f)

        def leaf_map(group_id: str, prefix: tuple[str, ...] = ()) -> dict[tuple[str, ...], DataItem]:
            out: dict[tuple[str, ...], DataItem] = {}
            for child in children_by_parent.get(group_id, []):
                if child.name.upper() == "FILLER" or child.redefines is not None:
                    continue
                path = (*prefix, child.name.upper())
                if child.pic is not None:
                    out[path] = child
                else:
                    out.update(leaf_map(child.id, path))
            return out

        src_leaves = leaf_map(src_group.id)
        for target in stmt.targets:
            dst_group = self.symbols.resolve(target)
            if dst_group is None:
                continue
            dst_leaves = leaf_map(dst_group.id)
            for path, src_field in src_leaves.items():
                dst_field = dst_leaves.get(path)
                if dst_field is not None:
                    self.emit(
                        Move(
                            source=Ref(field=src_field.id),
                            targets=[Ref(field=dst_field.id)],
                            src=stmt.src,
                        )
                    )

    def arithmetic(self, stmt: ast.Arithmetic) -> Compute:
        operands = [self.expr(o) for o in stmt.operands]
        seconds = [self.expr(s.target) for s in stmt.second]
        if not stmt.giving:
            targets = [ArithTarget(ref=self.as_ref(s.target), rounded=s.rounded) for s in stmt.second]
            return Compute(verb=stmt.verb, targets=targets, expr=_sum(operands), src=stmt.src)

        giving = [self.target(t) for t in stmt.giving]
        if len(seconds) > 1:
            self.error("CS2001", f"{stmt.verb} ... GIVING takes one {stmt.preposition} operand", stmt.src)
        if stmt.verb == "ADD":
            expr = _sum(operands + seconds)
        elif stmt.verb == "SUBTRACT":
            expr = BinOp(op="-", left=seconds[0], right=_sum(operands))
        elif stmt.verb == "MULTIPLY":
            expr = BinOp(op="*", left=operands[0], right=seconds[0])
        elif stmt.preposition == "INTO":
            expr = BinOp(op="/", left=seconds[0], right=operands[0])
        else:
            expr = BinOp(op="/", left=operands[0], right=seconds[0])
        if stmt.remainder is not None:
            return Compute(
                verb="DIVIDE",
                targets=giving,
                expr=expr,
                remainder=self.ref(stmt.remainder),
                src=stmt.src,
            )
        return Compute(verb="COMPUTE", targets=giving, expr=expr, src=stmt.src)

    def size_error(
        self,
        on_error: tuple[ast.Stmt, ...] | None,
        not_on_error: tuple[ast.Stmt, ...] | None,
        src: SrcLoc,
    ) -> None:
        if on_error is None and not_on_error is None:
            return
        join = self.new_block()
        on_block = self.new_block() if on_error is not None else join
        not_block = self.new_block() if not_on_error is not None else join
        self.branch(SizeError(), on_block, not_block, src)
        for block, body in ((on_block, on_error), (not_block, not_on_error)):
            if body is not None:
                self.start(block)
                self.stmts(body)
                self.jump(join)
        self.start(join)

    def if_(self, stmt: ast.If) -> None:
        join = self.new_block()
        then_block = self.new_block()
        else_block = self.new_block() if stmt.else_ else join
        self.branch(self.cond(stmt.cond), then_block, else_block, stmt.src)
        self.start(then_block)
        self.stmts(stmt.then)
        self.jump(join)
        if stmt.else_:
            self.start(else_block)
            self.stmts(stmt.else_)
            self.jump(join)
        self.start(join)

    def evaluate(self, stmt: ast.Evaluate) -> None:
        end = self.new_block()
        for when in stmt.whens:
            test = self.when_test(stmt.subjects, when)
            if test == _FALSE:
                continue  # can never match
            body = self.new_block()
            if test == _TRUE:
                self.jump(body, when.src)
                self.start(body)
                self.stmts(when.body)
                self.jump(end)
                self.start(self.new_block())  # following WHENs are unreachable
                continue
            nxt = self.new_block()
            self.branch(test, body, nxt, when.src)
            self.start(body)
            self.stmts(when.body)
            self.jump(end)
            self.start(nxt)
        if stmt.other is not None:
            self.stmts(stmt.other)
        self.jump(end)
        self.start(end)

    def when_test(self, subjects: tuple[ast.Expr | ast.Cond | bool, ...], when: ast.When) -> Cond | str:
        alternatives = []
        for objects in when.alternatives:
            parts = [self.when_pair(s, o, when.src) for s, o in zip(subjects, objects, strict=True)]
            alternatives.append(_combine("and", parts))
        return _combine("or", alternatives)

    def when_pair(self, subject: ast.Expr | ast.Cond | bool, obj: ast.WhenObject, src: SrcLoc) -> Cond | str:
        if isinstance(obj, ast.WhenAny):
            return _TRUE
        if isinstance(subject, bool):
            if isinstance(obj, ast.WhenBool):
                return _TRUE if obj.value == subject else _FALSE
            if isinstance(obj, ast.WhenCond):
                when_cond = self.cond(obj.cond)
                return Not(operand=when_cond) if obj.negated != (not subject) else when_cond
        elif isinstance(subject, _EXPR_TYPES):
            if isinstance(obj, ast.WhenValue):
                left = self.expr(subject)
                value = self.expr(obj.value)
                test: Cond = Cmp(op="=", left=left, right=value)
                if obj.thru is not None:
                    test = Logic(
                        kind="and",
                        operands=[
                            Cmp(op=">=", left=left, right=value),
                            Cmp(op="<=", left=left, right=self.expr(obj.thru)),
                        ],
                    )
                return Not(operand=test) if obj.negated else test
        elif isinstance(obj, ast.WhenBool):
            subject_cond = self.cond(subject)
            return subject_cond if obj.value else Not(operand=subject_cond)
        self.unsupported("this EVALUATE subject / WHEN object combination", src)
        return _FALSE

    def perform(self, stmt: ast.Perform) -> None:
        loop = stmt.loop
        src = stmt.src
        if isinstance(loop, ast.Times):
            counter = self.counter()
            self.emit(Move(source=self.expr(loop.count), targets=[counter], src=src))
            header, body, exit_ = self.new_block(), self.new_block(), self.new_block()
            self.jump(header)
            self.start(header)
            self.branch(Cmp(op=">", left=counter, right=_lit(0)), body, exit_, src)
            self.start(body)
            self.perform_body(stmt)
            self.emit(Compute(verb="SUBTRACT", targets=[ArithTarget(ref=counter)], expr=_lit(1), src=src))
            self.jump(header)
            self.start(exit_)
        elif isinstance(loop, ast.Until):
            body, exit_ = self.new_block(), self.new_block()
            if loop.test_after:
                self.jump(body)
                self.start(body)
                self.perform_body(stmt)
                self.branch(self.cond(loop.cond), exit_, body, src)
            else:
                header = self.new_block()
                self.jump(header)
                self.start(header)
                self.branch(self.cond(loop.cond), exit_, body, src)
                self.start(body)
                self.perform_body(stmt)
                self.jump(header)
            self.start(exit_)
        elif isinstance(loop, ast.Varying):
            clauses = [
                (loop.var, loop.from_, loop.by, loop.until),
                *((a.var, a.from_, a.by, a.until) for a in loop.after),
            ]
            self._emit_varying(clauses, 0, loop.test_after, stmt)
        else:
            self.perform_body(stmt)

    def _emit_varying(
        self,
        clauses: list[tuple[ast.Name, ast.Expr, ast.Expr, ast.Cond]],
        idx: int,
        test_after: bool,
        stmt: ast.Perform,
    ) -> None:
        if idx >= len(clauses):
            self.perform_body(stmt)
            return
        v_name, v_from, v_by, v_until = clauses[idx]
        src = stmt.src
        var = self.ref(v_name)
        increment = Compute(verb="ADD", targets=[ArithTarget(ref=var)], expr=self.expr(v_by), src=src)
        self.emit(Move(source=self.expr(v_from), targets=[var], src=src))
        body, exit_ = self.new_block(), self.new_block()
        if test_after:
            step = self.new_block()
            self.jump(body)
            self.start(body)
            self._emit_varying(clauses, idx + 1, test_after, stmt)
            self.branch(self.cond(v_until), exit_, step, src)
            self.start(step)
            self.emit(increment)
            self.jump(body)
        else:
            header = self.new_block()
            self.jump(header)
            self.start(header)
            self.branch(self.cond(v_until), exit_, body, src)
            self.start(body)
            self._emit_varying(clauses, idx + 1, test_after, stmt)
            self.emit(increment)
            self.jump(header)
        self.start(exit_)

    def perform_body(self, stmt: ast.Perform) -> None:
        if stmt.body is not None:
            self.stmts(stmt.body)
            return
        assert stmt.para is not None
        first = self.perform_range(stmt.para, stmt.src)
        last = self.perform_range(stmt.thru, stmt.src) if stmt.thru is not None else first
        if first is None or last is None:
            return
        para = self.names[id(first[0])]
        end = self.names[id(last[1])]
        self.emit(PerformCall(para=para, thru=None if end == para else end, src=stmt.src))

    def perform_range(self, name: str, src: SrcLoc) -> tuple[ast.Paragraph, ast.Paragraph] | None:
        targets = self.symbols.perform_targets(name, self.section)
        if len(targets) != 1:  # semantic analysis reported it
            return None
        return targets[0]

    def counter(self) -> Ref:
        number = sum(1 for f in self.fields if f.name.startswith("$TIMES-")) + 1
        item = DataItem(
            id=f"t{number}",
            name=f"$TIMES-{number}",
            level=77,
            offset=self.storage_end,
            length=_COUNTER_LENGTH,
            usage="COMP",
            pic=_COUNTER_PIC,
            src=self.checked.program.src,
        )
        self.fields.append(item)
        self.storage_end += _COUNTER_LENGTH
        return Ref(field=item.id)

    # ------------------------------------------------------------ expressions / conditions

    def ref(self, name: ast.Name) -> Ref:
        symbol = self.symbols.resolve(name)
        assert isinstance(symbol, DataItem), f"unresolved data name {name.name}"  # semantic checked
        refmod = None
        if name.refmod is not None:
            start, length = name.refmod
            refmod = (self.expr(start), self.expr(length) if length is not None else None)
        return Ref(field=symbol.id, subscripts=[self.expr(s) for s in name.subscripts], refmod=refmod)

    def as_ref(self, expr: ast.Expr) -> Ref:
        assert isinstance(expr, ast.Name), "receiving field must be a name"  # semantic checked
        return self.ref(expr)

    def target(self, target: ast.ArithTarget) -> ArithTarget:
        return ArithTarget(ref=self.as_ref(target.target), rounded=target.rounded)

    def expr(self, expr: ast.Expr) -> Expr:
        if isinstance(expr, ast.Name):
            return self.ref(expr)
        if isinstance(expr, ast.Lit):
            return LitExpr(value=expr.value)
        if isinstance(expr, ast.BinOp):
            return BinOp(op=expr.op, left=self.expr(expr.left), right=self.expr(expr.right))
        return Neg(operand=self.expr(expr.operand))

    def condition_name(self, name: ast.Name) -> Cond:
        symbol = self.symbols.resolve(name)
        assert symbol is not None and not isinstance(symbol, DataItem), f"not an 88-level: {name.name}"
        if name.subscripts:
            self.unsupported("subscripted condition-name", name.src)
        return CondName(condition=symbol.id)

    def cond(self, cond: ast.Cond) -> Cond:
        if isinstance(cond, ast.Compare):
            return Cmp(op=cond.op, left=self.expr(cond.left), right=self.expr(cond.right))
        if isinstance(cond, ast.ClassCond):
            return ClassTest(operand=self.expr(cond.operand), test=cond.test)
        if isinstance(cond, ast.CondRef):
            return self.condition_name(cond.name)
        if isinstance(cond, ast.Logic):
            kind: Literal["and", "or"] = "and" if cond.op == "AND" else "or"
            return Logic(kind=kind, operands=[self.cond(c) for c in cond.operands])
        return Not(operand=self.cond(cond.operand))

    # ------------------------------------------------------------ diagnostics

    def error(self, code: str, message: str, src: SrcLoc) -> None:
        self.diagnostics.append(Diagnostic(code=code, severity="error", message=message, src=src))

    def unsupported(self, what: str, src: SrcLoc) -> None:
        self.error("CS9001", f"unsupported: {what}", src)


def _paragraph_names(paragraphs: tuple[ast.Paragraph, ...]) -> list[str]:
    """IR paragraph names, unique: duplicates are qualified with their section."""

    def base(para: ast.Paragraph) -> str:
        return (para.name or para.section or ENTRY_PARAGRAPH).upper()

    counts = Counter(base(p) for p in paragraphs)
    names: list[str] = []
    used: set[str] = set()
    for para in paragraphs:
        name = base(para)
        if counts[name] > 1 and para.section is not None:
            name = f"{name} OF {para.section.upper()}"
        unique, n = name, 2
        while unique in used:
            unique, n = f"{name}#{n}", n + 1
        used.add(unique)
        names.append(unique)
    return names


def _lit(value: int) -> LitExpr:
    return LitExpr(value=NumLit(value=str(value)))


def _sum(exprs: list[Expr]) -> Expr:
    total = exprs[0]
    for expr in exprs[1:]:
        total = BinOp(op="+", left=total, right=expr)
    return total


def _combine(kind: Literal["and", "or"], parts: list[Cond | str]) -> Cond | str:
    """AND / OR over conditions and the _TRUE / _FALSE sentinels."""
    absorbing, neutral = (_FALSE, _TRUE) if kind == "and" else (_TRUE, _FALSE)
    if absorbing in parts:
        return absorbing
    conds = [p for p in parts if not isinstance(p, str)]
    if not conds:
        return neutral
    if len(conds) == 1:
        return conds[0]
    return Logic(kind=kind, operands=conds)
