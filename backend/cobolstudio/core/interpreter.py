"""Deterministic executor for COBOL-IR programs (C-07)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_DOWN, Decimal, DivisionByZero, InvalidOperation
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
    StrLit,
)
from cobolstudio.contracts.layout import LayoutField
from cobolstudio.contracts.trace import FieldChange, RunOutcome, RuntimeErr, Trace, TraceEvent
from cobolstudio.core.datamodel.codec import decode
from cobolstudio.core.datamodel.store import store

Value: TypeAlias = Decimal | str | bytes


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


def run(program: Program, stdin: list[str] | None = None, step_limit: int = 100_000) -> Trace:
    """Execute ``program`` and return a contract-validated instruction trace."""
    if step_limit < 1:
        raise ValueError("step_limit must be at least 1")
    machine = _Machine(program, stdin or [], step_limit)
    return machine.run()


class _Machine:
    def __init__(self, program: Program, stdin: list[str], step_limit: int) -> None:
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
                    self._event(paragraph, block, index, op, src, output=output, before=before)
                    paragraph, block, index = next_paragraph, next_block, next_index
                    continue

                terminator = current.terminator
                if len(self.events) >= self.step_limit:
                    status = "step_limit"
                    error = RuntimeErr(code="CS4001", message=f"step limit ({self.step_limit}) exceeded")
                    break
                src = getattr(terminator, "src", None)
                branch_taken = None
                if isinstance(terminator, Jump):
                    block = terminator.target
                    index = 0
                elif isinstance(terminator, Branch):
                    branch_taken = self._condition(terminator.cond)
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
                self._event(paragraph, current.id, -1, terminator.op, src, branch_taken=branch_taken)
        except _RuntimeFault as fault:
            status = "runtime_error"
            error = RuntimeErr(code=fault.code, message=str(fault), src=fault.src)
        except (InvalidOperation, DivisionByZero, OverflowError, ValueError, TypeError) as fault:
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

    def _instruction(
        self, instr: object, paragraph: str, block: str, index: int
    ) -> tuple[str, str, int, SrcLoc | None, str, str | None]:
        src = getattr(instr, "src", None)
        if isinstance(instr, Move):
            value = self._expr(instr.source)
            for target in instr.targets:
                self._write_ref(target, value, False)
        elif isinstance(instr, Compute):
            value = self._expr(instr.expr)
            self.size_error = False
            for target in instr.targets:
                result = self._arithmetic_target_value(instr, target, value)
                if instr.verb == "DIVIDE" and instr.remainder is not None:
                    dividend, divisor = self._division_operands(instr)
                    quotient = (dividend / divisor).to_integral_value(rounding=ROUND_DOWN)
                    result = value
                    self._write_ref(instr.remainder, dividend - quotient * divisor, False)
                self.size_error |= self._write_ref(target.ref, result, target.rounded)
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
            output = "".join(self._display(self._expr(item)) for item in instr.items)
            self.stdout += output if instr.no_advancing else output + "\n"
            return paragraph, block, index + 1, src, instr.op, output
        elif isinstance(instr, Accept):
            value = self._accept(instr, src)
            self._write_ref(instr.target, value, False)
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
            self._write_ref(Ref(field=condition.field), value, False)
        elif isinstance(instr, Initialize):
            for target in instr.targets:
                self._initialize_target(target)
        return paragraph, block, index + 1, src, getattr(instr, "op", "UNKNOWN"), None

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
        if instr.verb == "DIVIDE" and instr.remainder is None:
            return old / operand
        return operand

    def _division_operands(self, instr: Compute) -> tuple[Decimal, Decimal]:
        if isinstance(instr.expr, BinOp) and instr.expr.op == "/":
            return self._number(self._expr(instr.expr.left)), self._number(self._expr(instr.expr.right))
        raise _RuntimeFault("CS7004", "DIVIDE REMAINDER requires a division expression", instr.src)

    def _expr(self, expr: Expr) -> Value:
        if isinstance(expr, Ref):
            return self._read_ref(expr)
        if isinstance(expr, LitExpr):
            return self._literal(expr.value)
        if isinstance(expr, Neg):
            value = self._expr(expr.operand)
            return -self._number(value)
        if isinstance(expr, BinOp):
            left, right = self._expr(expr.left), self._expr(expr.right)
            if expr.op == "+":
                if isinstance(left, str) or isinstance(right, str):
                    return self._display(left) + self._display(right)
                return left + right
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
            return literal.value
        if isinstance(literal, FigLit):
            return {
                "ZERO": Decimal(0),
                "SPACE": " ",
                "HIGH-VALUE": "\xff",
                "LOW-VALUE": "\x00",
                "QUOTE": '"',
            }[literal.value]
        raise _RuntimeFault("CS7005", "unknown literal")

    def _condition(self, cond: Cond) -> bool:
        if isinstance(cond, Cmp):
            left, right = self._expr(cond.left), self._expr(cond.right)
            if isinstance(left, Decimal) and isinstance(right, Decimal):
                pass
            else:
                left, right = self._display(left).rstrip(), self._display(right).rstrip()
            return {
                "=": left == right,
                "<>": left != right,
                "<": left < right,
                "<=": left <= right,
                ">": left > right,
                ">=": left >= right,
            }[cond.op]
        if isinstance(cond, CondName):
            definition = self.conditions.get(cond.condition)
            if definition is None:
                raise _RuntimeFault("CS7003", f"unknown condition {cond.condition}")
            value = self._read_ref(Ref(field=definition.field))
            if any(value == self._literal(item) for item in definition.values):
                return True
            return any(self._literal(low) <= value <= self._literal(high) for low, high in definition.ranges)
        if isinstance(cond, ClassTest):
            value = self._expr(cond.operand)
            number = self._number(value) if not isinstance(value, str) else None
            if cond.test == "NUMERIC":
                return isinstance(value, Decimal) or value.strip().isdigit()
            if cond.test == "ALPHABETIC":
                return isinstance(value, str) and value.isalpha()
            if number is None:
                return False
            return {"POSITIVE": number > 0, "NEGATIVE": number < 0, "ZERO": number == 0}[cond.test]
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

    def _read_ref(self, ref: Ref) -> Value:
        field = self._field(ref.field)
        offset, length, name = self._ref_location(ref, field)
        if field.pic is None:
            return bytes(self.storage[offset : offset + length])
        raw = bytes(self.storage[offset : offset + length])
        value = decode(raw, self._layout_field(field, name, length))
        if ref.refmod is not None:
            start = int(self._number(self._expr(ref.refmod[0]))) - 1
            size = int(self._number(self._expr(ref.refmod[1]))) if ref.refmod[1] else len(str(value)) - start
            return str(value)[start : start + size]
        return value

    def _write_ref(self, ref: Ref, value: Value, rounded: bool) -> bool:
        field = self._field(ref.field)
        offset, length, name = self._ref_location(ref, field)
        layout = self._layout_field(field, name, length)
        if ref.refmod is not None:
            start = int(self._number(self._expr(ref.refmod[0]))) - 1
            size = int(self._number(self._expr(ref.refmod[1]))) if ref.refmod[1] else length - start
            text = bytes(self.storage[offset : offset + length]).decode("ascii", errors="replace")
            replacement = self._display(value)
            changed = (text[:start] + replacement[:size].ljust(size) + text[start + size :]).encode(
                "ascii", errors="replace"
            )[:length]
            self.storage[offset : offset + length] = changed.ljust(length, b" ")
            return False
        if field.pic is None:
            raw = (
                value[:length].ljust(length, b" ")
                if isinstance(value, bytes)
                else self._display(value).encode("ascii", errors="replace")[:length].ljust(length, b" ")
            )
            self.storage[offset : offset + length] = raw
            return False
        raw, size_error = store(layout, value if isinstance(value, str) else value, rounded)
        if not size_error:
            self.storage[offset : offset + length] = raw
        return size_error

    def _field(self, field_id: str) -> DataItem:
        try:
            return self.fields[field_id]
        except KeyError as exc:
            raise _RuntimeFault("CS7003", f"unknown data item {field_id}") from exc

    def _ref_location(self, ref: Ref, field: DataItem) -> tuple[int, int, str]:
        offset = field.offset
        indices = [int(self._number(self._expr(subscript))) for subscript in ref.subscripts]
        dimensions: list[tuple[int, int]] = []
        item: DataItem | None = field
        while item is not None:
            if item.occurs:
                dimensions.append((item.occurs, item.length))
            item = self.fields.get(item.parent) if item.parent else None
        dimensions.reverse()
        if len(indices) != len(dimensions) and (indices or dimensions):
            raise _RuntimeFault("CS7006", f"{field.name} requires {len(dimensions)} subscript(s)", field.src)
        if indices and dimensions:
            for index, (bound, stride) in zip(indices, dimensions, strict=True):
                if not 1 <= index <= bound:
                    raise _RuntimeFault(
                        "CS7007", f"subscript {index} is out of range for {field.name}", field.src
                    )
                offset += (index - 1) * stride
        display_name = field.name + (f"({','.join(map(str, indices))})" if indices else "")
        return offset, field.length, display_name

    @staticmethod
    def _layout_field(field: DataItem, name: str, length: int) -> LayoutField:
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

    def _initialize_storage(self) -> None:
        for field in self.program.fields:
            for index in range(field.occurs or 1):
                offset = field.offset + index * field.length
                if field.pic is None:
                    continue
                value = (
                    self._literal(field.value)
                    if field.value is not None
                    else (Decimal(0) if field.pic.category == "NUMERIC" else " ")
                )
                layout = self._layout_field(field, field.name, field.length)
                raw, _ = store(layout, value, False)
                self.storage[offset : offset + field.length] = raw

    def _initialize_target(self, ref: Ref) -> None:
        field = self._field(ref.field)

        def initialize(item: DataItem, base_shift: int) -> None:
            for occurrence in range(item.occurs or 1):
                shift = base_shift + occurrence * item.length
                if item.children:
                    for child_id in item.children:
                        initialize(self._field(child_id), shift)
                elif item.pic is not None:
                    offset = item.offset + shift
                    value: Value = Decimal(0) if item.pic.category == "NUMERIC" else " "
                    raw, _ = store(self._layout_field(item, item.name, item.length), value, False)
                    self.storage[offset : offset + item.length] = raw

        initialize(field, 0)

    def _accept(self, instr: Accept, src: SrcLoc | None) -> Value:
        if instr.source != "SYSIN":
            now = datetime.now()
            values = {
                "DATE": now.strftime("%y%m%d"),
                "TIME": now.strftime("%H%M%S"),
                "DAY": now.strftime("%y%j"),
                "DAY-OF-WEEK": str(now.isoweekday()),
            }
            return values[instr.source]
        try:
            return next(self.stdin).rstrip("\r\n")
        except StopIteration as exc:
            raise _RuntimeFault("CS7008", "ACCEPT read past end of input", src) from exc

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
                size_error=self.size_error,
                changes=self._changes(before),
                stdout=output,
                call_depth=len(self.frames),
            )
        )

    def _changes(self, before: bytes | None) -> list[FieldChange]:
        if before is None:
            return []
        changes: list[FieldChange] = []
        for field in self.program.fields:
            if field.pic is None:
                continue
            for occurrence in range(field.occurs or 1):
                offset = field.offset + occurrence * field.length
                before_raw = before[offset : offset + field.length]
                after_raw = bytes(self.storage[offset : offset + field.length])
                if before_raw == after_raw:
                    continue
                layout = self._layout_field(field, field.name, field.length)
                try:
                    before_value = decode(before_raw, layout)
                except ValueError:
                    before_value = None
                try:
                    after_value = decode(after_raw, layout)
                except ValueError:
                    after_value = None
                changes.append(
                    FieldChange(
                        field=field.id,
                        name=field.name if field.occurs is None else f"{field.name}({occurrence + 1})",
                        before_hex=before_raw.hex(),
                        after_hex=after_raw.hex(),
                        before_value=self._display(before_value) if before_value is not None else None,
                        after_value=self._display(after_value) if after_value is not None else None,
                    )
                )
        return changes

    @staticmethod
    def _number(value: Value) -> Decimal:
        try:
            if isinstance(value, Decimal):
                return value
            if isinstance(value, bytes):
                value = value.decode("ascii")
            return Decimal(value.strip() or "0")
        except InvalidOperation as exc:
            raise _RuntimeFault("CS7009", f"expected numeric value, got {value!r}") from exc

    @staticmethod
    def _display(value: Value) -> str:
        if isinstance(value, Decimal):
            return format(value, "f")
        return value.decode("ascii", errors="replace") if isinstance(value, bytes) else value
