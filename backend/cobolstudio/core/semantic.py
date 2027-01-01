"""Semantic analysis: resolve names and check types on the parsed AST.

``analyze(program)`` lays out the DATA DIVISION (C-03), builds a symbol
table, checks every reference in the PROCEDURE DIVISION and returns the AST
with one rewrite: ``A = 1 OR F-YES`` where F-YES is an 88-level becomes a
condition reference, as GnuCOBOL reads it. Lowering (C-06) resolves names
again through the same ``Symbols`` object, so there is one resolver.

Rules and messages follow GnuCOBOL 3.1.2 (checked by probe programs): a
GnuCOBOL error is an error here, a GnuCOBOL warning is a warning.

Codes: CS3010 not defined, CS3011 ambiguous, CS3012 subscript count,
CS3013 subscript / reference modification out of bounds, CS3014
condition-name misuse, CS3015 not numeric, CS3016 invalid MOVE,
CS3017 VALUE clause.
"""

from __future__ import annotations

import difflib
from collections import defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation

from cobolstudio.contracts.common import Diagnostic, Severity, SrcLoc
from cobolstudio.contracts.ir import Condition88, DataItem, FigLit, NumLit, StrLit
from cobolstudio.core import ast
from cobolstudio.core.layout import LayoutResult, layout

Symbol = DataItem | Condition88


@dataclass(frozen=True)
class SemanticResult:
    program: ast.ProgramAst
    """The input AST with abbreviated 88-level relations rewritten."""
    layout: LayoutResult
    symbols: Symbols
    diagnostics: list[Diagnostic]
    """Layout diagnostics first, then semantic ones."""

    @property
    def ok(self) -> bool:
        return not any(d.severity == "error" for d in self.diagnostics)


class Symbols:
    """Name lookup over the laid-out data items, 88-levels and paragraphs."""

    def __init__(self, laid_out: LayoutResult, paragraphs: tuple[ast.Paragraph, ...]) -> None:
        self.items: dict[str, DataItem] = {item.id: item for item in laid_out.items}
        self._by_name: dict[str, list[Symbol]] = defaultdict(list)
        for item in laid_out.items:
            if item.name.upper() != "FILLER":
                self._by_name[item.name.upper()].append(item)
        for cond in laid_out.conditions:
            self._by_name[cond.name.upper()].append(cond)
        self.paragraphs = paragraphs

    # ------------------------------------------------------------ data names

    def candidates(self, name: ast.Name) -> list[Symbol]:
        """All symbols the (possibly qualified) name can refer to."""
        found = self._by_name.get(name.name.upper(), [])
        if not name.qualifiers:
            return list(found)
        wanted = [q.upper() for q in name.qualifiers]
        return [s for s in found if _qualifies(self.ancestors(s), wanted)]

    def resolve(self, name: ast.Name) -> Symbol | None:
        """The one symbol ``name`` refers to, or None if undefined / ambiguous."""
        found = self.candidates(name)
        return found[0] if len(found) == 1 else None

    def ancestors(self, symbol: Symbol) -> list[str]:
        """Names of the enclosing groups, innermost first (88: its field first)."""
        names: list[str] = []
        parent_id = symbol.field if isinstance(symbol, Condition88) else symbol.parent
        while parent_id is not None:
            parent = self.items[parent_id]
            names.append(parent.name.upper())
            parent_id = parent.parent
        return names

    def dimensions(self, symbol: Symbol) -> list[int]:
        """OCCURS counts that subscripts must index, outermost first."""
        dims: list[int] = []
        item_id: str | None = symbol.field if isinstance(symbol, Condition88) else symbol.id
        while item_id is not None:
            item = self.items[item_id]
            if item.occurs:
                dims.append(item.occurs)
            item_id = item.parent
        return dims[::-1]

    def qualified(self, symbol: Symbol) -> str:
        return " IN ".join([symbol.name.upper(), *self.ancestors(symbol)])

    def close_matches(self, name: str) -> list[str]:
        return difflib.get_close_matches(name.upper(), self._by_name.keys(), n=3)

    # ------------------------------------------------------------ paragraphs

    def perform_targets(self, name: str, section: str | None) -> list[tuple[ast.Paragraph, ast.Paragraph]]:
        """Candidate (first, last) paragraph ranges for ``PERFORM name``.

        A section name covers its first through last paragraph. Among several
        paragraphs of that name, the one in the current section wins.
        """
        key = name.upper()
        paras = [p for p in self.paragraphs if p.name is not None and p.name.upper() == key]
        if len(paras) > 1:
            local = [p for p in paras if section is not None and (p.section or "").upper() == section.upper()]
            if len(local) == 1:
                paras = local
        ranges = [(p, p) for p in paras]
        in_section = [p for p in self.paragraphs if p.section is not None and p.section.upper() == key]
        if in_section:
            ranges.append((in_section[0], in_section[-1]))
        return ranges


def analyze(program: ast.ProgramAst) -> SemanticResult:
    """Check a parsed program. Never raises; problems become diagnostics."""
    laid_out = layout(list(program.data))
    symbols = Symbols(laid_out, program.paragraphs)
    checker = _Checker(symbols)
    checker.check_values(laid_out)
    paragraphs = tuple(replace(p, body=checker.stmts(p.body, p.section)) for p in program.paragraphs)
    return SemanticResult(
        program=replace(program, paragraphs=paragraphs),
        layout=laid_out,
        symbols=symbols,
        diagnostics=[*laid_out.diagnostics, *checker.diagnostics],
    )


def _qualifies(ancestors: list[str], qualifiers: list[str]) -> bool:
    """Each qualifier must be an enclosing group, in order going outward."""
    position = 0
    for qualifier in qualifiers:
        try:
            position = ancestors.index(qualifier, position) + 1
        except ValueError:
            return False
    return True


def _display(name: ast.Name) -> str:
    return " IN ".join([name.name.upper(), *(q.upper() for q in name.qualifiers)])


def _is_numeric(item: DataItem) -> bool:
    return item.pic is not None and item.pic.category == "NUMERIC"


def _int_literal(expr: ast.Expr) -> int | None:
    if isinstance(expr, ast.Lit) and isinstance(expr.value, NumLit):
        try:
            value = Decimal(expr.value.value)
        except InvalidOperation:
            return None
        if value == value.to_integral_value():
            return int(value)
    return None


class _Checker:
    def __init__(self, symbols: Symbols) -> None:
        self.symbols = symbols
        self.diagnostics: list[Diagnostic] = []
        self.section: str | None = None

    def report(
        self,
        code: str,
        message: str,
        src: SrcLoc,
        hint: str | None = None,
        severity: Severity = "error",
    ) -> None:
        self.diagnostics.append(Diagnostic(code=code, severity=severity, message=message, src=src, hint=hint))

    # ------------------------------------------------------------ VALUE clauses

    def check_values(self, laid_out: LayoutResult) -> None:
        for item in laid_out.items:
            value, pic = item.value, item.pic
            if value is None or pic is None:
                continue

            def warn(message: str, hint: str, src: SrcLoc = item.src) -> None:
                self.report("CS3017", message, src, hint, severity="warning")

            if pic.category == "NUMERIC":
                if isinstance(value, StrLit):
                    warn("numeric value is expected", f"use a numeric literal for {pic.raw}")
                elif isinstance(value, FigLit) and value.value == "SPACE":
                    self.report(
                        "CS3017", "invalid VALUE clause", item.src, "use VALUE ZERO for a numeric item"
                    )
                elif isinstance(value, NumLit):
                    number = Decimal(value.value)
                    if number < 0 and not pic.signed:
                        self.report(
                            "CS3017", "data item not signed", item.src, f"add S to the PICTURE: S{pic.raw}"
                        )
                    scale = max(0, -int(number.as_tuple().exponent))
                    # Leading P (PP99) makes digits - scale negative: the value must be < .01.
                    limit = Decimal(10) ** (pic.digits - pic.scale)
                    if scale > pic.scale or abs(number) >= limit:
                        warn("value size exceeds data size", f"{value.value} does not fit PIC {pic.raw}")
            elif isinstance(value, NumLit):
                warn("alphanumeric value is expected", f"quote the value: VALUE '{value.value}'")
            elif isinstance(value, StrLit) and not value.all and len(value.value) > item.length:
                warn("value size exceeds data size", f"PIC {pic.raw} holds {item.length} characters")

    # ------------------------------------------------------------ names

    def lookup(self, name: ast.Name) -> Symbol | None:
        """Resolve a name, reporting undefined / ambiguous; check subscripts."""
        found = self.symbols.candidates(name)
        if not found:
            close = self.symbols.close_matches(name.name)
            hint = f"did you mean {', '.join(close)}?" if close else "declare it in WORKING-STORAGE"
            self.report("CS3010", f"'{_display(name)}' is not defined", name.src, hint)
            return None
        if len(found) > 1:
            options = ", ".join(self.symbols.qualified(s) for s in found)
            self.report(
                "CS3011",
                f"'{_display(name)}' is ambiguous; needs qualification",
                name.src,
                f"qualify it with OF: {options}",
            )
            return None
        symbol = found[0]
        self.subscripts(name, symbol)
        return symbol

    def subscripts(self, name: ast.Name, symbol: Symbol) -> None:
        dims = self.symbols.dimensions(symbol)
        label = name.name.upper()
        if name.subscripts and not dims:
            self.report("CS3012", f"'{label}' cannot be subscripted", name.src, f"{label} has no OCCURS")
        elif len(name.subscripts) != len(dims) and (name.subscripts or dims):
            wanted = "one subscript" if len(dims) == 1 else f"{len(dims)} subscripts"
            self.report(
                "CS3012",
                f"'{label}' requires {wanted}",
                name.src,
                f"write {label}({' '.join('n' * len(dims))})",
            )
        else:
            for sub, bound in zip(name.subscripts, dims, strict=True):
                self.integer(sub)
                value = _int_literal(sub)
                if value is not None and not 1 <= value <= bound:
                    self.report(
                        "CS3013",
                        f"subscript of '{label}' out of bounds: {value}",
                        name.src,
                        f"{label} OCCURS {bound} TIMES: use 1 to {bound}",
                    )
        if name.refmod is not None and isinstance(symbol, DataItem):
            self.refmod(name, symbol)

    def refmod(self, name: ast.Name, item: DataItem) -> None:
        start_expr, length_expr = name.refmod or (None, None)
        assert start_expr is not None
        label = name.name.upper()
        self.integer(start_expr)
        start = _int_literal(start_expr)
        if start is not None and not 1 <= start <= item.length:
            self.report(
                "CS3013",
                f"offset of '{label}' out of bounds: {start}",
                name.src,
                f"{label} is {item.length} bytes",
            )
            return
        if length_expr is not None:
            self.integer(length_expr)
            length = _int_literal(length_expr)
            if length is not None and (length < 1 or (start or 1) + length - 1 > item.length):
                self.report(
                    "CS3013",
                    f"length of '{label}' out of bounds: {length}",
                    name.src,
                    f"{label} is {item.length} bytes",
                )

    def data(self, name: ast.Name) -> DataItem | None:
        """A reference that must be a data item (not an 88-level)."""
        symbol = self.lookup(name)
        if isinstance(symbol, Condition88):
            self.report(
                "CS3014",
                f"condition-name not allowed here: '{name.name.upper()}'",
                name.src,
                f"{name.name.upper()} is an 88-level; use the field {self.symbols.items[symbol.field].name}",
            )
            return None
        return symbol

    # ------------------------------------------------------------ expressions

    def expr(self, expr: ast.Expr, numeric: bool = False) -> None:
        """Check every name in an expression; optionally require numeric values."""
        if isinstance(expr, ast.Name):
            item = self.data(expr)
            if numeric and item is not None and not _is_numeric(item):
                self.report(
                    "CS3015",
                    f"'{expr.name.upper()}' is not a numeric value",
                    expr.src,
                    "use a numeric (PIC 9) item",
                )
        elif isinstance(expr, ast.Lit):
            if numeric and not (isinstance(expr.value, NumLit) or expr.value == FigLit(value="ZERO")):
                self.report(
                    "CS3015",
                    f"'{expr.value.value}' is not a numeric value",
                    expr.src,
                    "use a numeric literal",
                )
        elif isinstance(expr, ast.BinOp):
            self.expr(expr.left, numeric=True)
            self.expr(expr.right, numeric=True)
        else:
            self.expr(expr.operand, numeric=True)

    def integer(self, expr: ast.Expr) -> None:
        """Subscripts and reference modifiers: integer items or literals."""
        if isinstance(expr, ast.Name):
            item = self.data(expr)
            if item is not None and not (_is_numeric(item) and item.pic is not None and item.pic.scale == 0):
                self.report(
                    "CS3015",
                    f"'{expr.name.upper()}' is not an integer value",
                    expr.src,
                    "use an integer (PIC 9) item",
                )
        else:
            self.expr(expr, numeric=True)

    def receiver(self, target: ast.Expr, message: str) -> None:
        """A receiving field of arithmetic (message names the GnuCOBOL wording)."""
        if not isinstance(target, ast.Name):
            self.report(
                "CS3015",
                f"'{_lit_text(target)}' is not a numeric name",
                _src(target),
                "the result needs a data item",
            )
            return
        item = self.data(target)
        if item is not None and not _is_numeric(item):
            self.report(
                "CS3015", f"'{target.name.upper()}' {message}", target.src, "use a numeric (PIC 9) item"
            )

    # ------------------------------------------------------------ conditions

    def cond(self, cond: ast.Cond) -> ast.Cond:
        if isinstance(cond, ast.Compare):
            if cond.abbreviated and isinstance(cond.right, ast.Name):
                symbol = self.symbols.resolve(cond.right)
                if isinstance(symbol, Condition88):
                    # GnuCOBOL: "A = 1 OR F-YES" reads F-YES as a condition name.
                    return self.cond(ast.CondRef(name=cond.right))
            self.expr(cond.left)
            self.expr(cond.right)
            return cond
        if isinstance(cond, ast.ClassCond):
            self.expr(cond.operand)
            return cond
        if isinstance(cond, ast.CondRef):
            symbol = self.lookup(cond.name)
            if isinstance(symbol, DataItem):
                self.report(
                    "CS3014",
                    "invalid expression",
                    cond.name.src,
                    f"{cond.name.name.upper()} is not an 88-level condition name; compare it instead",
                )
            return cond
        if isinstance(cond, ast.Logic):
            return replace(cond, operands=tuple(self.cond(c) for c in cond.operands))
        return replace(cond, operand=self.cond(cond.operand))

    # ------------------------------------------------------------ statements

    def stmts(self, stmts: tuple[ast.Stmt, ...], section: str | None) -> tuple[ast.Stmt, ...]:
        self.section = section
        return tuple(self.stmt(s) for s in stmts)

    def opt_stmts(self, stmts: tuple[ast.Stmt, ...] | None) -> tuple[ast.Stmt, ...] | None:
        return None if stmts is None else self.stmts(stmts, self.section)

    def stmt(self, stmt: ast.Stmt) -> ast.Stmt:
        if isinstance(stmt, ast.Move):
            self.move(stmt)
        elif isinstance(stmt, ast.Compute):
            for target in stmt.targets:
                self.receiver(target.target, "is not a numeric or numeric-edited name")
            self.expr(stmt.expr, numeric=True)
            return replace(
                stmt,
                on_size_error=self.opt_stmts(stmt.on_size_error),
                not_on_size_error=self.opt_stmts(stmt.not_on_size_error),
            )
        elif isinstance(stmt, ast.Arithmetic):
            self.arithmetic(stmt)
            return replace(
                stmt,
                on_size_error=self.opt_stmts(stmt.on_size_error),
                not_on_size_error=self.opt_stmts(stmt.not_on_size_error),
            )
        elif isinstance(stmt, ast.If):
            return replace(
                stmt,
                cond=self.cond(stmt.cond),
                then=self.stmts(stmt.then, self.section),
                else_=self.stmts(stmt.else_, self.section),
            )
        elif isinstance(stmt, ast.Evaluate):
            return self.evaluate(stmt)
        elif isinstance(stmt, ast.Perform):
            return self.perform(stmt)
        elif isinstance(stmt, ast.Display):
            for item in stmt.items:
                self.expr(item)
        elif isinstance(stmt, ast.Accept):
            self.data(stmt.target)
        elif isinstance(stmt, ast.SetTrue):
            for name in stmt.names:
                symbol = self.lookup(name)
                if isinstance(symbol, DataItem):
                    self.report(
                        "CS3014",
                        "invalid SET statement",
                        name.src,
                        f"SET ... TO TRUE needs an 88-level; {name.name.upper()} is a data item",
                    )
        elif isinstance(stmt, ast.Initialize):
            for target in stmt.targets:
                self.data(target)
        elif isinstance(stmt, ast.StringStmt):
            for source in stmt.sources:
                self.expr(source.value)
                if source.delimited_by is not None:
                    self.expr(source.delimited_by)
            self.data(stmt.into)
            if stmt.pointer is not None:
                ptr = self.data(stmt.pointer)
                if ptr is not None and not _is_numeric(ptr):
                    self.report(
                        "CS3015",
                        f"STRING POINTER '{stmt.pointer.name.upper()}' is not numeric",
                        stmt.pointer.src,
                    )
        elif isinstance(stmt, ast.InspectStmt):
            self.data(stmt.target)
            if stmt.tally_counter is not None:
                counter = self.data(stmt.tally_counter)
                if counter is not None and not _is_numeric(counter):
                    self.report(
                        "CS3015",
                        f"INSPECT TALLYING counter '{stmt.tally_counter.name.upper()}' is not numeric",
                        stmt.tally_counter.src,
                    )
            if stmt.tally_pattern is not None:
                self.expr(stmt.tally_pattern)
            if stmt.replace_from is not None:
                self.expr(stmt.replace_from)
            if stmt.replace_to is not None:
                self.expr(stmt.replace_to)
        elif isinstance(stmt, ast.UnstringStmt):
            self.data(stmt.source)
            for d in stmt.delimiters:
                self.expr(d.value)
            for target in stmt.targets:
                self.data(target)
            if stmt.pointer is not None:
                ptr = self.data(stmt.pointer)
                if ptr is not None and not _is_numeric(ptr):
                    self.report(
                        "CS3015",
                        f"UNSTRING POINTER '{stmt.pointer.name.upper()}' is not numeric",
                        stmt.pointer.src,
                    )
            if stmt.tallying is not None:
                cnt = self.data(stmt.tallying)
                if cnt is not None and not _is_numeric(cnt):
                    self.report(
                        "CS3015",
                        f"UNSTRING TALLYING '{stmt.tallying.name.upper()}' is not numeric",
                        stmt.tallying.src,
                    )
        return stmt

    def move(self, stmt: ast.Move) -> None:
        if stmt.corresponding:
            if not isinstance(stmt.source, ast.Name):
                self.report("CS3016", "MOVE CORRESPONDING requires a group name", stmt.src)
                return
            src_item = self.data(stmt.source)
            if src_item is not None and src_item.pic is not None:
                self.report(
                    "CS3016",
                    f"MOVE CORRESPONDING source '{stmt.source.name.upper()}' is not a group item",
                    stmt.source.src,
                )
            for target in stmt.targets:
                dst_item = self.data(target)
                if dst_item is not None and dst_item.pic is not None:
                    self.report(
                        "CS3016",
                        f"MOVE CORRESPONDING target '{target.name.upper()}' is not a group item",
                        target.src,
                    )
            return
        self.expr(stmt.source)
        source = stmt.source
        source_item = self.symbols.resolve(source) if isinstance(source, ast.Name) else None
        source_numeric = (isinstance(source, ast.Lit) and isinstance(source.value, NumLit)) or (
            isinstance(source_item, DataItem) and _is_numeric(source_item)
        )
        source_zero = isinstance(source, ast.Lit) and source.value == FigLit(value="ZERO")
        source_space = isinstance(source, ast.Lit) and source.value == FigLit(value="SPACE")
        source_alphabetic = (
            isinstance(source_item, DataItem)
            and source_item.pic is not None
            and source_item.pic.category == "ALPHABETIC"
        )
        source_fraction = (
            isinstance(source_item, DataItem)
            and _is_numeric(source_item)
            and source_item.pic is not None
            and source_item.pic.scale > 0
        )
        for target in stmt.targets:
            item = self.data(target)
            if item is None or item.pic is None:
                continue  # unresolved, or a group target: any MOVE is allowed
            category = item.pic.category
            if category == "NUMERIC" and source_space:
                self.report(
                    "CS3016",
                    "MOVE of figurative constant SPACE to numeric item used",
                    target.src,
                    "MOVE ZERO to clear a numeric item",
                )
            elif category == "ALPHANUMERIC" and source_fraction:
                self.report(
                    "CS3016",
                    "invalid MOVE statement",
                    target.src,
                    "a numeric item with decimal places cannot be moved to an alphanumeric item;"
                    " MOVE it to a numeric-edited item first",
                )
            elif (category == "ALPHABETIC" and (source_numeric or source_zero)) or (
                category == "NUMERIC" and source_alphabetic
            ):
                self.report(
                    "CS3016",
                    "invalid MOVE statement",
                    target.src,
                    "numeric and alphabetic (PIC A) items cannot be moved to each other",
                )

    def arithmetic(self, stmt: ast.Arithmetic) -> None:
        for operand in stmt.operands:
            self.expr(operand, numeric=True)
        if stmt.giving:
            for second in stmt.second:
                self.expr(second.target, numeric=True)
            for target in stmt.giving:
                self.receiver(target.target, "is not a numeric name")
        else:
            for target in stmt.second:
                self.receiver(target.target, "is not a numeric name")
        if stmt.remainder is not None:
            self.receiver(stmt.remainder, "is not a numeric name")

    def evaluate(self, stmt: ast.Evaluate) -> ast.Evaluate:
        subjects: list[ast.Expr | ast.Cond | bool] = []
        for subject in stmt.subjects:
            if isinstance(subject, bool):
                subjects.append(subject)
            elif isinstance(subject, (ast.Name, ast.Lit, ast.BinOp, ast.Neg)):
                self.expr(subject)
                subjects.append(subject)
            else:
                subjects.append(self.cond(subject))
        whens = []
        for when in stmt.whens:
            alternatives = tuple(tuple(self.when_object(o) for o in objects) for objects in when.alternatives)
            whens.append(replace(when, alternatives=alternatives, body=self.stmts(when.body, self.section)))
        return replace(stmt, subjects=tuple(subjects), whens=tuple(whens), other=self.opt_stmts(stmt.other))

    def when_object(self, obj: ast.WhenObject) -> ast.WhenObject:
        if isinstance(obj, ast.WhenValue):
            self.expr(obj.value)
            if obj.thru is not None:
                self.expr(obj.thru)
        elif isinstance(obj, ast.WhenCond):
            return replace(obj, cond=self.cond(obj.cond))
        return obj

    def perform(self, stmt: ast.Perform) -> ast.Perform:
        for target in (stmt.para, stmt.thru):
            if target is not None:
                self.paragraph(target, stmt.src)
        loop = stmt.loop
        if isinstance(loop, ast.Times):
            self.integer(loop.count)
        elif isinstance(loop, ast.Until):
            loop = replace(loop, cond=self.cond(loop.cond))
        elif isinstance(loop, ast.Varying):
            item = self.data(loop.var)
            if item is not None and not _is_numeric(item):
                self.report(
                    "CS3015",
                    f"PERFORM VARYING '{loop.var.name.upper()}' is not a numeric field",
                    loop.var.src,
                    "the VARYING counter needs a numeric (PIC 9) item",
                )
            self.expr(loop.from_, numeric=True)
            self.expr(loop.by, numeric=True)
            checked_after: list[ast.VaryingAfter] = []
            for clause in loop.after:
                a_item = self.data(clause.var)
                if a_item is not None and not _is_numeric(a_item):
                    self.report(
                        "CS3015",
                        f"PERFORM VARYING AFTER '{clause.var.name.upper()}' is not a numeric field",
                        clause.var.src,
                        "the AFTER counter needs a numeric (PIC 9) item",
                    )
                self.expr(clause.from_, numeric=True)
                self.expr(clause.by, numeric=True)
                checked_after.append(replace(clause, until=self.cond(clause.until)))
            loop = replace(loop, until=self.cond(loop.until), after=tuple(checked_after))
        return replace(stmt, loop=loop, body=self.opt_stmts(stmt.body))

    def paragraph(self, name: str, src: SrcLoc) -> None:
        targets = self.symbols.perform_targets(name, self.section)
        if not targets:
            known = [p.name for p in self.symbols.paragraphs if p.name]
            close = difflib.get_close_matches(name.upper(), [k.upper() for k in known], n=3)
            hint = f"did you mean {', '.join(close)}?" if close else "add the paragraph or fix the name"
            self.report("CS3010", f"'{name.upper()}' is not defined", src, hint)
        elif len(targets) > 1:
            self.report(
                "CS3011",
                f"'{name.upper()}' is ambiguous; needs qualification",
                src,
                "defined as "
                + ", ".join(
                    f"{first.name or name.upper()} IN {first.section}"
                    if first.section
                    else (first.name or "")
                    for first, _ in targets
                )
                + "; rename one of them",
            )


def _lit_text(expr: ast.Expr) -> str:
    return str(expr.value.value) if isinstance(expr, ast.Lit) else "expression"


def _src(expr: ast.Expr) -> SrcLoc:
    return expr.src
