"""Data Division layout: data entries -> DataItems, Condition88s, RecordLayouts.

The parser (C-04) turns DATA DIVISION source into ``DataEntry`` records in
source order; ``layout()`` builds the level hierarchy and computes byte
offsets and lengths. Sizes and rules follow GnuCOBOL 3.1.2 defaults:
- DISPLAY: one byte per digit/character (sign overpunched, no extra byte).
- COMP (binary-size 1-2-4-8): 1-2 digits = 1 byte, 3-4 = 2, 5-9 = 4,
  10-18 = 8; more than 18 digits is an error.
- COMP-3: digits // 2 + 1 bytes.
- USAGE on a group applies to its elementary items.
- REDEFINES must name the preceding item at the same level; below 01 the
  redefining item may not be larger. A larger 01 REDEFINES is allowed.

Diagnostics: CS3001 invalid PICTURE, CS3002 level-number structure,
CS3003 PICTURE/USAGE clause, CS3004 REDEFINES, CS9001 unsupported.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from cobolstudio.contracts.common import Diagnostic, Pic, SrcLoc, Usage
from cobolstudio.contracts.ir import Condition88, DataItem, Literal_
from cobolstudio.contracts.layout import LayoutField, RecordLayout
from cobolstudio.core.pic import parse_pic

Section = Literal["WORKING-STORAGE", "LINKAGE", "FILE", "LOCAL-STORAGE"]

_ErrorFn = Callable[[str, str, SrcLoc], None]

_VALID_LEVELS = frozenset([*range(1, 50), 66, 77, 88])
MAX_OCCURS = 10_000
MAX_OCCURRENCES = 50_000
MAX_STORAGE_BYTES = 1_048_576


@dataclass(frozen=True)
class DataEntry:
    """One DATA DIVISION entry as written in source (parser output)."""

    level: int
    name: str
    """Data name, or "FILLER" for an unnamed item."""
    src: SrcLoc
    pic: str | None = None
    usage: Usage | None = None
    """None means: inherit from the group, else DISPLAY."""
    occurs: int | None = None
    redefines: str | None = None
    value: Literal_ | None = None
    values: tuple[Literal_, ...] = ()
    """88-level VALUE list."""
    ranges: tuple[tuple[Literal_, Literal_], ...] = ()
    """88-level VALUE ... THRU ... pairs."""
    section: Section = "WORKING-STORAGE"


@dataclass(frozen=True)
class LayoutResult:
    items: list[DataItem]
    """Every non-88 item in source order."""
    conditions: list[Condition88]
    records: list[RecordLayout]
    """One per 01-level item (77s are not records)."""
    diagnostics: list[Diagnostic]

    @property
    def ok(self) -> bool:
        return not any(d.severity == "error" for d in self.diagnostics)


@dataclass(eq=False)
class _Node:
    entry: DataEntry
    id: str
    parent: _Node | None
    usage: Usage
    children: list[_Node] = field(default_factory=list)
    conditions: list[DataEntry] = field(default_factory=list)
    pic: Pic | None = None
    redefines: _Node | None = None
    occurs: int | None = None
    offset: int = 0
    length: int = 1

    @property
    def extent(self) -> int:
        """Bytes taken by all occurrences."""
        return self.length * (self.occurs or 1)


def layout(entries: list[DataEntry]) -> LayoutResult:
    """Lay out DATA DIVISION entries. Never raises; problems become diagnostics."""
    diagnostics: list[Diagnostic] = []

    def error(code: str, message: str, src: SrcLoc) -> None:
        diagnostics.append(Diagnostic(code=code, severity="error", message=message, src=src))

    roots = _build_tree(entries, error)
    for root in roots:
        _check_occurrences(root, 1, error)
    for root in roots:
        _resolve_redefines(root, roots, error)
    for root in roots:
        _size(root, error)
    _place(roots)
    total_storage = 0
    offending_root: _Node | None = None
    for root in roots:
        root_end = root.offset + root.extent
        if root_end > total_storage:
            total_storage = root_end
            if total_storage > MAX_STORAGE_BYTES and offending_root is None:
                offending_root = root
    if total_storage > MAX_STORAGE_BYTES and offending_root is not None:
        msg = (
            f"unsupported: working storage ({total_storage} bytes) exceeds limit of {MAX_STORAGE_BYTES} bytes"
        )
        error("CS9001", msg, offending_root.entry.src)

    items: list[DataItem] = []
    conditions: list[Condition88] = []
    records: list[RecordLayout] = []
    for root in roots:
        for node in _walk(root):
            items.append(_data_item(node))
            for n, cond in enumerate(node.conditions, start=len(conditions) + 1):
                conditions.append(
                    Condition88(
                        id=f"c{n}",
                        name=cond.name,
                        field=node.id,
                        values=list(cond.values),
                        ranges=list(cond.ranges),
                        src=cond.src,
                    )
                )
        if root.entry.level == 1:
            records.append(_record(root))
    return LayoutResult(items=items, conditions=conditions, records=records, diagnostics=diagnostics)


def _build_tree(entries: list[DataEntry], error: _ErrorFn) -> list[_Node]:
    roots: list[_Node] = []
    stack: list[_Node] = []
    last: _Node | None = None
    count = 0
    for entry in entries:
        if entry.level not in _VALID_LEVELS:
            error("CS3002", f"invalid level number {entry.level}", entry.src)
            continue
        if entry.level == 66:
            error("CS9001", "unsupported: RENAMES (level 66)", entry.src)
            continue
        if entry.level == 88:
            if last is None:
                error("CS3002", f"88-level '{entry.name}' has no data item", entry.src)
            else:
                last.conditions.append(entry)
            continue

        if entry.level in (1, 77):
            stack.clear()
            parent = None
        else:
            popped: _Node | None = None
            while stack and stack[-1].entry.level >= entry.level:
                popped = stack.pop()
            if not stack or stack[-1].entry.level == 77:
                error("CS3002", "level number must begin with 01 or 77", entry.src)
                last = None
                continue
            if popped is not None and popped.entry.level != entry.level:
                # Closing a deeper item must land on a sibling level.
                error(
                    "CS3002",
                    f"no previous data item of level {entry.level:02d}",
                    entry.src,
                )
                last = None
                continue
            parent = stack[-1]

        effective_occurs = entry.occurs
        if entry.occurs == 0:
            error("CS9001", "unsupported: OCCURS 0 TIMES", entry.src)
            effective_occurs = None
        elif entry.occurs is not None and entry.occurs > MAX_OCCURS:
            error(
                "CS9001",
                f"unsupported: OCCURS {entry.occurs} exceeds limit of {MAX_OCCURS}",
                entry.src,
            )
            effective_occurs = None

        count += 1
        usage = entry.usage or (parent.usage if parent else "DISPLAY")
        node = _Node(entry=entry, id=f"f{count}", parent=parent, usage=usage, occurs=effective_occurs)
        (parent.children if parent else roots).append(node)
        stack.append(node)
        last = node
    return roots


def _check_occurrences(node: _Node, parent_mult: int, error: _ErrorFn) -> None:
    mult = parent_mult * (node.occurs or 1)
    if mult > MAX_OCCURRENCES:
        error(
            "CS9001",
            f"unsupported: total occurrences ({mult}) exceed limit of {MAX_OCCURRENCES}",
            node.entry.src,
        )
        node.occurs = None
        mult = parent_mult
    for child in node.children:
        _check_occurrences(child, mult, error)


def _resolve_redefines(node: _Node, roots: list[_Node], error: _ErrorFn) -> None:
    siblings = node.parent.children if node.parent else roots
    target_name = node.entry.redefines
    if target_name is not None:
        index = siblings.index(node)
        # The original is the nearest earlier sibling that is not itself a redefinition.
        original = next(
            (s for s in reversed(siblings[:index]) if s.entry.redefines is None),
            None,
        )
        named = [s for s in siblings[:index] if s.entry.name.upper() == target_name.upper()]
        if original is not None and original.entry.name.upper() == target_name.upper():
            node.redefines = original
        elif named and named[-1].entry.redefines is not None:
            # GnuCOBOL: a REDEFINES must name the original, not another redefinition.
            error("CS3004", f"'{target_name}' is not the original definition", node.entry.src)
        elif named:
            error("CS3004", "REDEFINES must follow the original definition", node.entry.src)
        else:
            error("CS3004", f"'{target_name}' is not defined", node.entry.src)
    for child in node.children:
        _resolve_redefines(child, roots, error)


def _size(node: _Node, error: _ErrorFn) -> None:
    entry = node.entry
    if node.children:
        if entry.pic is not None:
            error("CS3003", f"group item '{entry.name}' cannot have PICTURE clause", entry.src)
        for child in node.children:
            _size(child, error)
        node.length = max(1, sum(c.extent for c in node.children if c.redefines is None))
    elif entry.pic is None:
        error("CS3003", f"PICTURE clause required for '{entry.name}'", entry.src)
    else:
        parsed = parse_pic(entry.pic, entry.src)
        if isinstance(parsed, Diagnostic):
            error(parsed.code, parsed.message, entry.src)
        else:
            node.pic = parsed
            node.length = _storage_size(parsed, node.usage, entry.src, error)

    target = node.redefines
    if target is not None and entry.level != 1 and node.extent > target.extent:
        error(
            "CS3004",
            f"size of '{entry.name}' larger than size of '{target.entry.name}'",
            entry.src,
        )


def _storage_size(pic: Pic, usage: Usage, src: SrcLoc, error: _ErrorFn) -> int:
    if usage == "DISPLAY":
        return pic.digits
    if pic.category != "NUMERIC":
        error("CS3003", f"PICTURE clause not compatible with USAGE {usage}", src)
        return pic.digits
    if usage == "COMP-3":
        return pic.digits // 2 + 1
    if pic.digits > 18:
        error("CS3003", "binary field cannot be larger than 18 digits", src)
        return 8
    for max_digits, size in ((2, 1), (4, 2), (9, 4)):
        if pic.digits <= max_digits:
            return size
    return 8


def _place(roots: list[_Node]) -> None:
    """Assign byte offsets in program storage, 01/77 items one after another."""
    end = 0
    for root in roots:
        if root.redefines is not None:
            root.offset = root.redefines.offset
        else:
            root.offset = end
        end = max(end, root.offset + root.extent)
        _place_children(root)


def _place_children(node: _Node) -> None:
    cursor = node.offset
    for child in node.children:
        if child.redefines is not None:
            child.offset = child.redefines.offset
        else:
            child.offset = cursor
            cursor += child.extent
        _place_children(child)


def _walk(node: _Node) -> list[_Node]:
    nodes = [node]
    for child in node.children:
        nodes.extend(_walk(child))
    return nodes


def _data_item(node: _Node) -> DataItem:
    entry = node.entry
    return DataItem(
        id=node.id,
        name=entry.name,
        level=entry.level,
        parent=node.parent.id if node.parent else None,
        children=[c.id for c in node.children],
        offset=node.offset,
        length=node.length,
        usage=node.usage,
        pic=node.pic,
        occurs=node.occurs,
        redefines=node.redefines.id if node.redefines else None,
        value=entry.value,
        section=entry.section,
        src=entry.src,
    )


def _record(root: _Node) -> RecordLayout:
    paths: dict[int, str] = {}
    fields: list[LayoutField] = []
    for node in _walk(root):
        parent_path = paths.get(id(node.parent)) if node.parent else None
        path = f"{parent_path}.{node.entry.name}" if parent_path else node.entry.name
        paths[id(node)] = path
        fields.append(
            LayoutField(
                path=path,
                name=node.entry.name,
                level=node.entry.level,
                offset=node.offset - root.offset,
                length=node.length,
                usage=node.usage,
                pic=node.pic,
                occurs=node.occurs,
                redefines=paths.get(id(node.redefines)) if node.redefines else None,
                is_group=bool(node.children),
                src=node.entry.src,
            )
        )
    return RecordLayout(name=root.entry.name, length=root.length, fields=fields, src=root.entry.src)
