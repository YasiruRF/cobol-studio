"""Deterministic executor for COBOL-IR programs (C-07).

Semantics follow GnuCOBOL (the oracle, see AGENTS.md section 7):

- MOVE always stores the truncated value. Arithmetic keeps the receiver
  unchanged on a size error only when ON SIZE ERROR / NOT ON SIZE ERROR is
  coded; lowering marks that by ending the block with a ``SizeError`` branch.
- Division by zero is a size error, never a crash.
- Alphanumeric storage is handled as latin-1 so HIGH-VALUE (0xFF) and
  LOW-VALUE (0x00) round-trip byte for byte.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, DivisionByZero, InvalidOperation, Overflow
from itertools import product
from typing import TypeAlias

from cobolstudio.contracts.common import SrcLoc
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
    FigLit,
    Initialize,
    InspectOp,
    Jump,
    LitExpr,
    Logic,
    Move,
    Neg,
    Not,
    NumLit,
    ParaEnd,
    PerformCall,
    Program,
    Ref,
    SetTrue,
    SizeError,
    Stop,
    StringOp,
    StrLit,
    UnstringOp,
)
from cobolstudio.contracts.layout import LayoutField
from cobolstudio.contracts.trace import FieldChange, RunOutcome, RuntimeErr, Trace, TraceEvent
from cobolstudio.core.datamodel.codec import decode
from cobolstudio.core.datamodel.store import store
from cobolstudio.core.layout import MAX_OCCURRENCES, MAX_STORAGE_BYTES

_TEXT = "latin-1"


@dataclass(frozen=True)
class _Figurative:
    """A figurative constant or ALL "lit": ``pattern`` repeated to the receiver's length."""

    pattern: bytes
    zero: bool = False

    def fill(self, length: int) -> bytes:
        return (self.pattern * (length // len(self.pattern) + 1))[:length]


_FIGURATIVES = {
    "ZERO": _Figurative(b"0", zero=True),
    "SPACE": _Figurative(b" "),
    "HIGH-VALUE": _Figurative(b"\xff"),
    "LOW-VALUE": _Figurative(b"\x00"),
    "QUOTE": _Figurative(b'"'),
}

Value: TypeAlias = Decimal | str | _Figurative


@dataclass
class _Frame:
    paragraph: str
    block: str
    index: int
    last_paragraph: str


class _RuntimeFault(Exception):
    def __init__(self, code: str, message: str, src: SrcLoc | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.src = src


# ACCEPT FROM DATE/TIME reads this unless the caller passes ``now``, so traces are reproducible.
DEFAULT_CLOCK = datetime(2026, 1, 1)


def _exceeds_occurrences(program: Program) -> tuple[str, int] | None:
    by_id = {field.id: field for field in program.fields}
    for field in program.fields:
        mult = 1
        item: DataItem | None = field
        while item is not None:
            if item.occurs:
                mult *= item.occurs
                if mult > MAX_OCCURRENCES:
                    return field.name, mult
            item = by_id.get(item.parent) if item.parent else None
    return None


def _limit_error_trace(program: Program, message: str) -> Trace:
    return Trace(
        program_id=program.program_id,
        executor="interpreter",
        granularity="instruction",
        initial_storage_hex="",
        events=[],
        outcome=RunOutcome(
            status="runtime_error",
            exit_code=None,
            stdout="",
            error=RuntimeErr(code="CS7002", message=message),
            steps=0,
        ),
    )


def run(
    program: Program,
    stdin: list[str] | None = None,
    step_limit: int = 100_000,
    now: datetime = DEFAULT_CLOCK,
) -> Trace:
    """Execute ``program`` and return a contract-validated instruction trace."""
    if step_limit < 1:
        raise ValueError("step_limit must be at least 1")
    if program.storage_size > MAX_STORAGE_BYTES:
        return _limit_error_trace(
            program,
            f"program storage ({program.storage_size} bytes) exceeds limit of {MAX_STORAGE_BYTES} bytes",
        )
    overflow = _exceeds_occurrences(program)
    if overflow is not None:
        name, mult = overflow
        return _limit_error_trace(
            program,
            f"total occurrences for {name} ({mult}) exceed limit of {MAX_OCCURRENCES}",
        )
    machine = _Machine(program, stdin or [], step_limit, now)
    return machine.run()


class _Machine:
    def __init__(self, program: Program, stdin: list[str], step_limit: int, now: datetime) -> None:
        self.now = now
        self.program = program
        self.stdin = iter(stdin)
        self.step_limit = step_limit
        self.fields = {field.id: field for field in program.fields}
        self.paragraphs = {paragraph.name: paragraph for paragraph in program.paragraphs}
        self.blocks = {
            paragraph.name: {block.id: block for block in paragraph.blocks}
            for paragraph in program.paragraphs
        }
        self.conditions = {condition.id: condition for condition in program.conditions}
        self.occurrences = {field.id: self._occurrences(field) for field in program.fields}
        self.storage = bytearray(b" " * program.storage_size)
        self.events: list[TraceEvent] = []
        self.stdout = ""
        self.size_error = False
        self.frames: list[_Frame] = []
        self._initialize_storage()

    def run(self) -> Trace:
        initial = self.storage.hex()
        paragraph = self.program.entry_paragraph
        block = self.paragraphs[paragraph].entry_block
        index = 0
        status = "completed"
        error = None
        try:
            while True:
                current = self._block(paragraph, block)
                if index < len(current.instrs):
                    instruction = current.instrs[index]
                    if len(self.events) >= self.step_limit:
                        status = "step_limit"
                        error = RuntimeErr(code="CS4001", message=f"step limit ({self.step_limit}) exceeded")
                        break
                    before = bytes(self.storage)
                    next_paragraph, next_block, next_index, src, op, output = self._instruction(
                        instruction, paragraph, block, index
                    )
                    self._event(
                        paragraph,
                        block,
                        index,
                        op,
                        src,
                        output=output,
                        before=before,
                        size_error=isinstance(instruction, Compute) and self.size_error,
                    )
                    paragraph, block, index = next_paragraph, next_block, next_index
                    continue

                terminator = current.terminator
                if len(self.events) >= self.step_limit:
                    status = "step_limit"
                    error = RuntimeErr(code="CS4001", message=f"step limit ({self.step_limit}) exceeded")
                    break
                src = getattr(terminator, "src", None)
                ended_paragraph = paragraph
                branch_taken = None
                branch_size_error = False
                if isinstance(terminator, Jump):
                    block = terminator.target
                    index = 0
                elif isinstance(terminator, Branch):
                    branch_taken = self._condition(terminator.cond)
                    branch_size_error = isinstance(terminator.cond, SizeError) and branch_taken
                    block = terminator.if_true if branch_taken else terminator.if_false
                    index = 0
                elif isinstance(terminator, ParaEnd):
                    if self.frames and paragraph == self.frames[-1].last_paragraph:
                        frame = self.frames.pop()
                        paragraph, block, index = frame.paragraph, frame.block, frame.index
                    elif terminator.next_para is not None:
                        paragraph = terminator.next_para
                        block = self.paragraphs[paragraph].entry_block
                        index = 0
                    else:
                        self._event(paragraph, block, -1, terminator.op, src)
                        break
                elif isinstance(terminator, Stop):
                    self._event(paragraph, block, -1, terminator.kind, src)
                    break
                self._event(
                    ended_paragraph,
                    current.id,
                    -1,
                    terminator.op,
                    src,
                    branch_taken=branch_taken,
                    size_error=branch_size_error,
                )
        except _RuntimeFault as fault:
            status = "runtime_error"
            error = RuntimeErr(code=fault.code, message=str(fault), src=fault.src)
        except (InvalidOperation, DivisionByZero, Overflow, OverflowError, ValueError, TypeError) as fault:
            status = "runtime_error"
            error = RuntimeErr(code="CS7002", message=str(fault))

        outcome = RunOutcome(
            status=status,
            exit_code=0 if status == "completed" else None,
            stdout=self.stdout,
            error=error,
            steps=len(self.events),
        )
        return Trace(
            program_id=self.program.program_id,
            executor="interpreter",
            granularity="instruction",
            initial_storage_hex=initial,
            events=self.events,
            outcome=outcome,
        )

    def _block(self, paragraph: str, block: str) -> BasicBlock:
        try:
            return self.blocks[paragraph][block]
        except KeyError as exc:
            raise _RuntimeFault("CS7003", f"invalid IR control-flow target: {paragraph}/{block}") from exc

    # ------------------------------------------------------------ statements

    def _instruction(
        self, instr: object, paragraph: str, block: str, index: int
    ) -> tuple[str, str, int, SrcLoc | None, str, str | None]:
        src = getattr(instr, "src", None)
        if isinstance(instr, Move):
            value = self._expr(instr.source)
            text = self._move_text(instr.source, value)
            for target in instr.targets:
                target_field = self._field(target.field)
                into_text = target.refmod is not None or not (
                    _is_numeric(target_field) or _is_numeric_edited(target_field)
                )
                self._write_ref(target, text if into_text else value)
        elif isinstance(instr, Compute):
            self._compute(instr, self._has_size_clause(paragraph, block, index))
        elif isinstance(instr, PerformCall):
            target = self.paragraphs.get(instr.para)
            if target is None:
                raise _RuntimeFault("CS7003", f"unknown paragraph {instr.para}", src)
            end = instr.thru or instr.para
            if end not in self.paragraphs:
                raise _RuntimeFault("CS7003", f"unknown paragraph {end}", src)
            self.frames.append(_Frame(paragraph, block, index + 1, end))
            return target.name, target.entry_block, 0, src, instr.op, None
        elif isinstance(instr, Display):
            output = "".join(self._display_item(item) for item in instr.items)
            self.stdout += output if instr.no_advancing else output + "\n"
            return paragraph, block, index + 1, src, instr.op, output
        elif isinstance(instr, Accept):
            self._write_ref(instr.target, self._accept(instr, src))
        elif isinstance(instr, SetTrue):
            condition = self.conditions.get(instr.condition)
            if condition is None:
                raise _RuntimeFault("CS7003", f"unknown condition {instr.condition}", src)
            value = (
                self._literal(condition.values[0])
                if condition.values
                else self._literal(condition.ranges[0][0])
                if condition.ranges
                else Decimal(0)
            )
            self._write_ref(Ref(field=condition.field), value)
        elif isinstance(instr, Initialize):
            for target in instr.targets:
                self._initialize_target(target)
        elif isinstance(instr, StringOp):
            self._exec_string(instr)
        elif isinstance(instr, InspectOp):
            self._exec_inspect(instr)
        elif isinstance(instr, UnstringOp):
            self._exec_unstring(instr)
        return paragraph, block, index + 1, src, getattr(instr, "op", "UNKNOWN"), None

    def _as_str(self, value: Value) -> str:
        if isinstance(value, _Figurative):
            return value.pattern.decode(_TEXT, errors="replace")
        if isinstance(value, Decimal):
            return format(value, "f")
        return str(value)

    def _exec_string(self, instr: StringOp) -> None:
        offset, length = self._span(instr.into)
        buf = bytearray(self.storage[offset : offset + length])
        pos = int(self._read_ref(instr.pointer)) - 1 if instr.pointer is not None else 0
        if pos < 0 or pos >= length:
            return
        for s in instr.sources:
            chunk = self._as_str(self._expr(s.value))
            if s.delimited_by is not None:
                delim = self._as_str(self._expr(s.delimited_by))
                if delim:
                    idx = chunk.find(delim)
                    if idx != -1:
                        chunk = chunk[:idx]
            for ch in chunk.encode(_TEXT, errors="replace"):
                if pos >= length:
                    break
                buf[pos] = ch
                pos += 1
        self.storage[offset : offset + length] = buf
        if instr.pointer is not None:
            self._write_ref(instr.pointer, Decimal(pos + 1))

    def _exec_inspect(self, instr: InspectOp) -> None:
        offset, length = self._span(instr.target)
        text = self.storage[offset : offset + length].decode(_TEXT, errors="replace")
        if instr.tally_counter is not None and instr.tally_mode is not None:
            existing = int(self._read_ref(instr.tally_counter))
            if instr.tally_mode == "CHARACTERS":
                count = len(text)
            else:
                pat = self._as_str(self._expr(instr.tally_pattern)) if instr.tally_pattern else ""
                if not pat:
                    count = 0
                elif instr.tally_mode == "ALL":
                    count = text.count(pat)
                else:  # LEADING
                    count = 0
                    idx = 0
                    while text.startswith(pat, idx):
                        count += 1
                        idx += len(pat)
            self._write_ref(instr.tally_counter, Decimal(existing + count))
        if instr.replace_mode is not None and instr.replace_from is not None and instr.replace_to is not None:
            src = self._as_str(self._expr(instr.replace_from))
            dst = self._as_str(self._expr(instr.replace_to))
            if src:
                if instr.replace_mode == "ALL":
                    text = text.replace(src, dst)
                elif instr.replace_mode == "FIRST":
                    text = text.replace(src, dst, 1)
                else:  # LEADING
                    parts: list[str] = []
                    idx = 0
                    while text.startswith(src, idx):
                        parts.append(dst)
                        idx += len(src)
                    text = "".join(parts) + text[idx:]
            raw = text.encode(_TEXT, errors="replace")[:length].ljust(length, b" ")
            self.storage[offset : offset + length] = raw

    def _exec_unstring(self, instr: UnstringOp) -> None:
        offset, length = self._span(instr.source)
        text = self.storage[offset : offset + length].decode(_TEXT, errors="replace")
        pos = int(self._read_ref(instr.pointer)) - 1 if instr.pointer is not None else 0
        if pos < 0 or pos >= len(text):
            return
        delims = [(self._as_str(self._expr(d.value)), d.all) for d in instr.delimiters]
        written = 0
        for target in instr.targets:
            if pos >= len(text):
                break
            best_idx = len(text)
            best_len = 0
            best_all = False
            for d_str, is_all in delims:
                if not d_str:
                    continue
                idx = text.find(d_str, pos)
                if idx != -1 and idx < best_idx:
                    best_idx = idx
                    best_len = len(d_str)
                    best_all = is_all
            part = text[pos:best_idx]
            numeric = target.refmod is None and _is_numeric(self._field(target.field))
            value: Value = Decimal(0) if numeric and not part.strip() else part
            self._write_ref(target, value)
            written += 1
            if best_len == 0:
                pos = len(text)
            else:
                pos = best_idx + best_len
                if best_all:
                    matched = text[best_idx : best_idx + best_len]
                    while text.startswith(matched, pos):
                        pos += best_len
        if instr.pointer is not None:
            self._write_ref(instr.pointer, Decimal(pos + 1))
        if instr.tallying is not None:
            existing = int(self._read_ref(instr.tallying))
            self._write_ref(instr.tallying, Decimal(existing + written))

    def _has_size_clause(self, paragraph: str, block: str, index: int) -> bool:
        """Lowering ends an arithmetic block with a SizeError branch iff the clause is coded."""
        current = self._block(paragraph, block)
        return (
            index == len(current.instrs) - 1
            and isinstance(current.terminator, Branch)
            and isinstance(current.terminator.cond, SizeError)
        )

    def _compute(self, instr: Compute, keep_on_error: bool) -> None:
        self.size_error = False
        if instr.verb == "DIVIDE" and instr.remainder is not None:
            self._divide_remainder(instr, instr.remainder, keep_on_error)
            return
        try:
            value = self._expr(instr.expr)
            results = [
                (target, self._arithmetic_target_value(instr, target, value)) for target in instr.targets
            ]
        except (DivisionByZero, InvalidOperation, Overflow):
            self.size_error = True
            return
        for target, result in results:
            if self._write_ref(target.ref, result, target.rounded, keep_on_error):
                self.size_error = True

    def _divide_remainder(self, instr: Compute, remainder: Ref, keep_on_error: bool) -> None:
        dividend, divisor = self._division_operands(instr)
        if divisor == 0:
            self.size_error = True
            return
        quotient = dividend / divisor
        for target in instr.targets:
            if self._write_ref(target.ref, quotient, target.rounded, keep_on_error):
                self.size_error = True
        if self.size_error and keep_on_error:
            return
        # The remainder uses the quotient as stored in its PIC, truncated (not ROUNDED).
        first = instr.targets[0].ref
        layout = self._layout_for(first)
        stored = decode(store(layout, quotient, False)[0], layout)
        if not isinstance(stored, Decimal):
            raise _RuntimeFault("CS7004", "DIVIDE REMAINDER requires a numeric quotient", instr.src)
        if self._write_ref(remainder, dividend - stored * divisor, False, keep_on_error):
            self.size_error = True

    def _arithmetic_target_value(self, instr: Compute, target: ArithTarget, value: Value) -> Value:
        if instr.verb == "COMPUTE":
            return value
        old, operand = self._number(self._read_ref(target.ref)), self._number(value)
        if instr.verb == "ADD":
            return old + operand
        if instr.verb == "SUBTRACT":
            return old - operand
        if instr.verb == "MULTIPLY":
            return old * operand
        return old / operand

    def _division_operands(self, instr: Compute) -> tuple[Decimal, Decimal]:
        if isinstance(instr.expr, BinOp) and instr.expr.op == "/":
            return self._number(self._expr(instr.expr.left)), self._number(self._expr(instr.expr.right))
        raise _RuntimeFault("CS7004", "DIVIDE REMAINDER requires a division expression", instr.src)

    # ----------------------------------------------------------- expressions

    def _expr(self, expr: Expr) -> Value:
        if isinstance(expr, Ref):
            return self._read_ref(expr)
        if isinstance(expr, LitExpr):
            return self._literal(expr.value)
        if isinstance(expr, Neg):
            return -self._number(self._expr(expr.operand))
        if isinstance(expr, BinOp):
            left, right = self._expr(expr.left), self._expr(expr.right)
            if expr.op == "+":
                return self._number(left) + self._number(right)
            if expr.op == "-":
                return self._number(left) - self._number(right)
            if expr.op == "*":
                return self._number(left) * self._number(right)
            if expr.op == "/":
                return self._number(left) / self._number(right)
            if expr.op == "**":
                return self._number(left) ** int(self._number(right))
        raise _RuntimeFault("CS7005", "unsupported expression")

    def _literal(self, literal: object) -> Value:
        if isinstance(literal, NumLit):
            return Decimal(literal.value)
        if isinstance(literal, StrLit):
            if literal.all and literal.value:
                return _Figurative(literal.value.encode(_TEXT, errors="replace"))
            return literal.value
        if isinstance(literal, FigLit):
            return _FIGURATIVES[literal.value]
        raise _RuntimeFault("CS7005", "unknown literal")

    # ------------------------------------------------------------ conditions

    def _condition(self, cond: Cond) -> bool:
        if isinstance(cond, Cmp):
            order = self._compare(self._expr(cond.left), self._expr(cond.right))
            return {
                "=": order == 0,
                "<>": order != 0,
                "<": order < 0,
                "<=": order <= 0,
                ">": order > 0,
                ">=": order >= 0,
            }[cond.op]
        if isinstance(cond, CondName):
            definition = self.conditions.get(cond.condition)
            if definition is None:
                raise _RuntimeFault("CS7003", f"unknown condition {cond.condition}")
            value = self._read_ref(Ref(field=definition.field))
            if any(self._compare(value, self._literal(item)) == 0 for item in definition.values):
                return True
            return any(
                self._compare(value, self._literal(low)) >= 0
                and self._compare(value, self._literal(high)) <= 0
                for low, high in definition.ranges
            )
        if isinstance(cond, ClassTest):
            return self._class_test(cond)
        if isinstance(cond, Logic):
            return (
                all(self._condition(item) for item in cond.operands)
                if cond.kind == "and"
                else any(self._condition(item) for item in cond.operands)
            )
        if isinstance(cond, Not):
            return not self._condition(cond.operand)
        if isinstance(cond, SizeError):
            return self.size_error
        raise _RuntimeFault("CS7005", "unsupported condition")

    def _compare(self, left: Value, right: Value) -> int:
        """Three-way compare: numeric when both sides are numbers, else space-padded bytes."""
        if isinstance(left, Decimal) and isinstance(right, Decimal):
            return (left > right) - (left < right)
        if isinstance(left, _Figurative) and isinstance(right, _Figurative):
            return self._compare_bytes(left.pattern, right.pattern)
        if isinstance(right, _Figurative):
            return -self._compare(right, left)
        if isinstance(left, _Figurative):
            if left.zero and isinstance(right, Decimal):
                return self._compare(Decimal(0), right)
            other = self._text(right)
            return self._compare_bytes(left.fill(max(len(other), 1)), other)
        return self._compare_bytes(self._text(left), self._text(right))

    @staticmethod
    def _compare_bytes(left: bytes, right: bytes) -> int:
        width = max(len(left), len(right))
        left, right = left.ljust(width, b" "), right.ljust(width, b" ")
        return (left > right) - (left < right)

    def _class_test(self, cond: ClassTest) -> bool:
        operand = cond.operand
        field: DataItem | None = None
        if isinstance(operand, Ref):
            ref_field = self._field(operand.field)
            offset, length, _ = self._ref_location(operand, ref_field)
            if operand.refmod is not None:
                start, size = self._refmod(operand, length)
                raw = bytes(self.storage[offset + start : offset + start + size])
            else:
                raw = bytes(self.storage[offset : offset + length])
                field = ref_field if _is_numeric(ref_field) else None
        else:
            raw = self._text(self._expr(operand))

        if cond.test == "ALPHABETIC":
            return field is None and all(
                byte == 0x20 or chr(byte).isascii() and chr(byte).isalpha() for byte in raw
            )
        if cond.test == "NUMERIC":
            if field is None:
                return bool(raw) and raw.isdigit()
            return self._valid_number(raw, field)
        if field is None or not self._valid_number(raw, field):
            return False
        number = decode(raw, self._layout(field, field.name, field.length))
        assert isinstance(number, Decimal)
        return {"POSITIVE": number > 0, "NEGATIVE": number < 0, "ZERO": number == 0}[cond.test]

    def _valid_number(self, raw: bytes, field: DataItem) -> bool:
        assert field.pic is not None
        if field.usage == "DISPLAY" and not field.pic.signed:
            return raw.isdigit()
        try:
            decode(raw, self._layout(field, field.name, field.length))
        except ValueError:
            return False
        return True

    # --------------------------------------------------------------- storage

    def _read_ref(self, ref: Ref) -> Value:
        field = self._field(ref.field)
        offset, length, name = self._ref_location(ref, field)
        if ref.refmod is not None:
            start, size = self._refmod(ref, length)
            return bytes(self.storage[offset + start : offset + start + size]).decode(_TEXT)
        raw = bytes(self.storage[offset : offset + length])
        if not _is_numeric(field):
            return raw.decode(_TEXT)
        return decode(raw, self._layout(field, name, length))

    def _write_ref(self, ref: Ref, value: Value, rounded: bool = False, keep_on_error: bool = False) -> bool:
        """Store ``value`` into ``ref``; return True on a size error."""
        field = self._field(ref.field)
        offset, length, name = self._ref_location(ref, field)
        if ref.refmod is not None:
            start, size = self._refmod(ref, length)
            self.storage[offset + start : offset + start + size] = self._fill(value, size)
            return False
        return self._store_at(field, offset, name, value, rounded, keep_on_error)

    def _store_at(
        self, field: DataItem, offset: int, name: str, value: Value, rounded: bool, keep_on_error: bool
    ) -> bool:
        length = field.length
        if not (_is_numeric(field) or _is_numeric_edited(field)):
            self.storage[offset : offset + length] = self._fill(value, length)
            return False
        if isinstance(value, _Figurative):
            if not value.zero:
                self.storage[offset : offset + length] = self._fill(value, length)
                return False
            value = Decimal(0)
        raw, size_error = store(self._layout(field, name, length), value, rounded)
        if not (size_error and keep_on_error):
            self.storage[offset : offset + length] = raw
        return size_error

    def _move_text(self, source: Expr, value: Value) -> Value:
        """What a numeric MOVE source looks like to an alphanumeric receiver (#46).

        A numeric field moves as its unsigned digits at PIC width ("005"); a
        numeric literal as its unsigned digits ("-3" -> "3"). GnuCOBOL-verified.
        """
        if not isinstance(value, Decimal):
            return value
        if isinstance(source, Ref) and source.refmod is None:
            pic = self._field(source.field).pic
            if pic is not None and _is_numeric(self._field(source.field)):
                scaled = int((abs(value) * (Decimal(10) ** pic.scale)).to_integral_value())
                return f"{scaled:0{pic.digits}d}"
        return format(abs(value), "f")

    def _fill(self, value: Value, length: int) -> bytes:
        if isinstance(value, _Figurative):
            return value.fill(length)
        return self._text(value)[:length].ljust(length, b" ")

    def _field(self, field_id: str) -> DataItem:
        try:
            return self.fields[field_id]
        except KeyError as exc:
            raise _RuntimeFault("CS7003", f"unknown data item {field_id}") from exc

    def _dimensions(self, field: DataItem) -> list[tuple[int, int]]:
        """(occurs, stride) for the field and every OCCURS ancestor, outermost first."""
        dimensions: list[tuple[int, int]] = []
        item: DataItem | None = field
        while item is not None:
            if item.occurs:
                dimensions.append((item.occurs, item.length))
            item = self.fields.get(item.parent) if item.parent else None
        dimensions.reverse()
        return dimensions

    def _occurrences(self, field: DataItem) -> list[tuple[int, str]]:
        """Every (offset, display name) the field occupies across all enclosing OCCURS."""
        dimensions = self._dimensions(field)
        result: list[tuple[int, str]] = []
        for indices in product(*(range(bound) for bound, _ in dimensions)):
            offset = field.offset + sum(
                i * stride for i, (_, stride) in zip(indices, dimensions, strict=True)
            )
            name = field.name + (f"({','.join(str(i + 1) for i in indices)})" if indices else "")
            result.append((offset, name))
        return result

    def _ref_location(self, ref: Ref, field: DataItem) -> tuple[int, int, str]:
        offset = field.offset
        indices = [int(self._number(self._expr(subscript))) for subscript in ref.subscripts]
        dimensions = self._dimensions(field)
        if len(indices) != len(dimensions):
            raise _RuntimeFault("CS7006", f"{field.name} requires {len(dimensions)} subscript(s)", field.src)
        for index, (bound, stride) in zip(indices, dimensions, strict=True):
            if not 1 <= index <= bound:
                raise _RuntimeFault(
                    "CS7007", f"subscript {index} is out of range for {field.name}", field.src
                )
            offset += (index - 1) * stride
        display_name = field.name + (f"({','.join(map(str, indices))})" if indices else "")
        return offset, field.length, display_name

    def _span(self, ref: Ref) -> tuple[int, int]:
        """Storage offset and length of ``ref``, with any reference modification applied."""
        offset, length, _ = self._ref_location(ref, self._field(ref.field))
        if ref.refmod is not None:
            start, length = self._refmod(ref, length)
            offset += start
        return offset, length

    def _refmod(self, ref: Ref, length: int) -> tuple[int, int]:
        assert ref.refmod is not None
        start = int(self._number(self._expr(ref.refmod[0]))) - 1
        size = int(self._number(self._expr(ref.refmod[1]))) if ref.refmod[1] is not None else length - start
        if start < 0 or size < 1 or start + size > length:
            raise _RuntimeFault("CS7007", f"reference modification ({start + 1}:{size}) is out of range")
        return start, size

    def _layout_for(self, ref: Ref) -> LayoutField:
        field = self._field(ref.field)
        _, length, name = self._ref_location(ref, field)
        return self._layout(field, name, length)

    @staticmethod
    def _layout(field: DataItem, name: str, length: int) -> LayoutField:
        return LayoutField(
            path=name,
            name=name,
            level=min(field.level, 49),
            offset=field.offset,
            length=length,
            usage=field.usage,
            pic=field.pic,
            occurs=field.occurs,
            redefines=field.redefines,
        )

    def _under_redefines(self, field: DataItem) -> bool:
        item: DataItem | None = field
        while item is not None:
            if item.redefines:
                return True
            item = self.fields.get(item.parent) if item.parent else None
        return False

    def _initialize_storage(self) -> None:
        for field in self.program.fields:
            if field.pic is None or (field.value is None and self._under_redefines(field)):
                continue
            value: Value = (
                self._literal(field.value)
                if field.value is not None
                else (Decimal(0) if _is_numeric(field) else " ")
            )
            for offset, name in self.occurrences[field.id]:
                self._store_at(field, offset, name, value, False, False)

    def _initialize_target(self, ref: Ref) -> None:
        field = self._field(ref.field)

        def initialize(item: DataItem, base_shift: int) -> None:
            for occurrence in range(item.occurs or 1):
                shift = base_shift + occurrence * item.length
                if item.children:
                    for child_id in item.children:
                        initialize(self._field(child_id), shift)
                elif item.pic is not None:
                    value: Value = Decimal(0) if _is_numeric(item) else " "
                    self._store_at(item, item.offset + shift, item.name, value, False, False)

        initialize(field, 0)

    def _accept(self, instr: Accept, src: SrcLoc | None) -> Value:
        if instr.source != "SYSIN":
            now = self.now
            values = {
                "DATE": now.strftime("%y%m%d"),
                "TIME": now.strftime("%H%M%S"),
                "DAY": now.strftime("%y%j"),
                "DAY-OF-WEEK": str(now.isoweekday()),
            }
            return values[instr.source]
        try:
            return next(self.stdin)
        except StopIteration as exc:
            raise _RuntimeFault("CS7008", "ACCEPT read past end of input", src) from exc

    # ----------------------------------------------------------------- trace

    def _event(
        self,
        paragraph: str,
        block: str,
        index: int,
        op: str,
        src: SrcLoc | None,
        branch_taken: bool | None = None,
        output: str | None = None,
        before: bytes | None = None,
        size_error: bool = False,
    ) -> None:
        self.events.append(
            TraceEvent(
                step=len(self.events),
                src=src,
                para=paragraph,
                block=block,
                instr_index=index,
                op=op,
                branch_taken=branch_taken,
                size_error=size_error,
                changes=self._changes(before),
                stdout=output,
                call_depth=len(self.frames),
            )
        )

    def _changes(self, before: bytes | None) -> list[FieldChange]:
        if before is None or before == self.storage:
            return []
        changes: list[FieldChange] = []
        for field in self.program.fields:
            if field.pic is None:
                continue
            for offset, name in self.occurrences[field.id]:
                before_raw = before[offset : offset + field.length]
                after_raw = bytes(self.storage[offset : offset + field.length])
                if before_raw == after_raw:
                    continue
                changes.append(
                    FieldChange(
                        field=field.id,
                        name=name,
                        before_hex=before_raw.hex(),
                        after_hex=after_raw.hex(),
                        before_value=self._change_value(before_raw, field, name),
                        after_value=self._change_value(after_raw, field, name),
                    )
                )
        return changes

    def _change_value(self, raw: bytes, field: DataItem, name: str) -> str | None:
        if not _is_numeric(field):
            return raw.decode(_TEXT)
        try:
            return self._display(decode(raw, self._layout(field, name, field.length)))
        except ValueError:
            return None

    # ---------------------------------------------------------------- values

    def _display_item(self, item: Expr) -> str:
        """DISPLAY text, as GnuCOBOL prints it: numeric fields keep their PIC width and sign."""
        value = self._expr(item)
        if isinstance(item, Ref) and item.refmod is None and isinstance(value, Decimal):
            field = self._field(item.field)
            assert field.pic is not None
            return _numeric_display(value, field.pic.digits, field.pic.scale, field.pic.signed)
        return self._display(value)

    @staticmethod
    def _number(value: Value) -> Decimal:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, _Figurative):
            if value.zero:
                return Decimal(0)
            raise _RuntimeFault("CS7009", "expected numeric value, got a figurative constant")
        try:
            return Decimal(value.strip() or "0")
        except InvalidOperation as exc:
            raise _RuntimeFault("CS7009", f"expected numeric value, got {value!r}") from exc

    @staticmethod
    def _display(value: Value) -> str:
        if isinstance(value, Decimal):
            return format(value, "f")
        if isinstance(value, _Figurative):
            return value.pattern.decode(_TEXT)
        return value

    def _text(self, value: Value) -> bytes:
        return self._display(value).encode(_TEXT, errors="replace")


def _is_numeric(field: DataItem) -> bool:
    return field.pic is not None and field.pic.category == "NUMERIC"


def _is_numeric_edited(field: DataItem) -> bool:
    return field.pic is not None and field.pic.category == "NUMERIC-EDITED"


def _numeric_display(value: Decimal, digits: int, scale: int, signed: bool) -> str:
    scaled = int((abs(value) * (Decimal(10) ** scale)).to_integral_value())
    text = f"{scaled:0{digits}d}"
    if scale:
        text = f"{text[: digits - scale]}.{text[digits - scale :]}"
    if signed:
        text = ("-" if value < 0 else "+") + text
    return text
