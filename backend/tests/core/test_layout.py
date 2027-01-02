"""Tests for PIC parsing and Data Division layout (C-03).

Every expected length/offset and error below was produced by GnuCOBOL 3.1.2
(`cobolstudio/gnucobol` image) using FUNCTION LENGTH on the same declarations.
"""

import pytest

from cobolstudio.contracts.common import Diagnostic, Pic, PicCategory, SrcLoc, Usage
from cobolstudio.contracts.ir import Literal_, StrLit
from cobolstudio.core.layout import (
    MAX_OCCURRENCES,
    MAX_OCCURS,
    MAX_STORAGE_BYTES,
    DataEntry,
    LayoutResult,
    Section,
    layout,
)
from cobolstudio.core.pic import parse_pic

SRC = SrcLoc(file="P.cbl", line=1)


def _e(
    level: int,
    name: str,
    pic: str | None = None,
    *,
    usage: Usage | None = None,
    occurs: int | None = None,
    redefines: str | None = None,
    value: Literal_ | None = None,
    values: tuple[Literal_, ...] = (),
    section: Section = "WORKING-STORAGE",
) -> DataEntry:
    return DataEntry(
        level=level,
        name=name,
        src=SRC,
        pic=pic,
        usage=usage,
        occurs=occurs,
        redefines=redefines,
        value=value,
        values=values,
        section=section,
    )


def _lengths(result: LayoutResult) -> dict[str, int]:
    return {item.name: item.length for item in result.items}


def _codes(result: LayoutResult) -> list[str]:
    return [d.code for d in result.diagnostics]


# ---------------------------------------------------------------- PIC parsing


@pytest.mark.parametrize(
    ("raw", "category", "digits", "scale", "signed"),
    [
        ("9", "NUMERIC", 1, 0, False),
        ("S9(7)V99", "NUMERIC", 9, 2, True),
        ("s9(3)v9(4)", "NUMERIC", 7, 4, True),
        ("SV99", "NUMERIC", 2, 2, True),
        ("99V", "NUMERIC", 2, 0, False),
        ("PP99", "NUMERIC", 2, 4, False),
        ("VPP99", "NUMERIC", 2, 4, False),
        ("SVPP99", "NUMERIC", 2, 4, True),
        ("SPP99", "NUMERIC", 2, 4, True),
        ("VP9", "NUMERIC", 1, 2, False),
        ("9(38)", "NUMERIC", 38, 0, False),
        ("X(10)", "ALPHANUMERIC", 10, 0, False),
        ("A(3)", "ALPHABETIC", 3, 0, False),
        ("9X", "ALPHANUMERIC", 2, 0, False),  # GnuCOBOL accepts mixed 9/X/A
        ("A9", "ALPHANUMERIC", 2, 0, False),
        ("X9X", "ALPHANUMERIC", 3, 0, False),
    ],
)
def test_parse_valid_pic(raw: str, category: PicCategory, digits: int, scale: int, signed: bool) -> None:
    assert parse_pic(raw) == Pic(raw=raw, category=category, digits=digits, scale=scale, signed=signed)


@pytest.mark.parametrize(
    ("raw", "code", "message"),
    [
        ("SX", "CS3001", "A or X cannot follow S"),
        ("XV9", "CS3001", "V cannot follow A or X"),
        ("V9V9", "CS3001", "V may only occur once in a PICTURE string"),
        ("9S", "CS3001", "S must be at start of PICTURE string"),
        ("9(0)", "CS3001", "number or constant in parentheses must be greater than zero"),
        ("S", "CS3001", "PICTURE string must contain at least one of the set A, X and 9"),
        ("9(39)", "CS3001", "numeric field cannot be larger than 38 digits"),
        ("99PP", "CS9001", "unsupported: P after 9 (scaling left of the decimal point)"),
        # P/V placement messages recorded from GnuCOBOL (issue #34).
        (
            "P9P",
            "CS3001",
            "a P which is before the decimal point cannot follow a P which is after the decimal point",
        ),
        ("PP9V9", "CS3001", "V cannot follow a P which is after the decimal point"),
        ("PV99", "CS3001", "V cannot follow a P which is after the decimal point"),
        ("PPV99", "CS3001", "V cannot follow a P which is after the decimal point"),
        ("P9P9", "CS3001", "P must be at start or end of PICTURE string"),
        ("N(4)", "CS9001", "unsupported: PICTURE symbol(s) N"),
    ],
)
def test_parse_invalid_pic(raw: str, code: str, message: str) -> None:
    diag = parse_pic(raw, SRC)
    assert isinstance(diag, Diagnostic)
    assert (diag.code, diag.message, diag.src) == (code, message, SRC)


# ---------------------------------------------------------------- storage sizes


@pytest.mark.parametrize(
    ("pic", "usage", "length"),
    [
        ("9", "DISPLAY", 1),
        ("S9(3)V99", "DISPLAY", 5),
        ("S9(7)V99", "DISPLAY", 9),
        ("X(10)", "DISPLAY", 10),
        ("9(1)", "COMP", 1),
        ("S9(2)", "COMP", 1),
        ("9(3)", "COMP", 2),
        ("9(4)", "COMP", 2),
        ("9(5)", "COMP", 4),
        ("9(9)", "COMP", 4),
        ("S9(10)", "COMP", 8),
        ("9(18)", "COMP", 8),
        ("9(1)", "COMP-3", 1),
        ("9(2)", "COMP-3", 2),
        ("9(4)", "COMP-3", 3),
        ("S9(5)", "COMP-3", 3),
        ("9(9)", "COMP-3", 5),
        ("S9(4)V99", "COMP-3", 4),
        ("9(18)", "COMP-3", 10),
    ],
)
def test_elementary_lengths_match_gnucobol(pic: str, usage: Usage, length: int) -> None:
    result = layout([_e(1, "F", pic, usage=usage)])
    assert result.ok
    assert result.items[0].length == length


def test_group_with_occurs_and_redefines():
    # GnuCOBOL: G1 = 20, G1C (one occurrence) = 3, G1F = 12.
    result = layout(
        [
            _e(1, "G1"),
            _e(5, "G1A", "X(3)"),
            _e(5, "G1B", "S9(5)", usage="COMP-3"),
            _e(5, "G1C", occurs=4),
            _e(10, "G1D", "99"),
            _e(10, "G1E", "X"),
            _e(5, "G1F", "X(12)", redefines="G1C"),
            _e(5, "G1G", "9(4)", usage="COMP"),
        ]
    )
    assert result.ok
    assert _lengths(result) == {
        "G1": 20,
        "G1A": 3,
        "G1B": 3,
        "G1C": 3,
        "G1D": 2,
        "G1E": 1,
        "G1F": 12,
        "G1G": 2,
    }
    offsets = {i.name: i.offset for i in result.items}
    assert offsets == {
        "G1": 0,
        "G1A": 0,
        "G1B": 3,
        "G1C": 6,
        "G1D": 6,
        "G1E": 8,
        "G1F": 6,
        "G1G": 18,
    }
    by_name = {i.name: i for i in result.items}
    assert by_name["G1F"].redefines == by_name["G1C"].id
    assert by_name["G1C"].occurs == 4
    assert by_name["G1D"].parent == by_name["G1C"].id


def test_group_usage_is_inherited():
    # GnuCOBOL: 01 G COMP (9(3), 9(9)) = 6; 01 H COMP-3 (S9(5)) = 3.
    result = layout(
        [
            _e(1, "G", usage="COMP"),
            _e(5, "G1", "9(3)"),
            _e(5, "G2", "9(9)"),
            _e(1, "H", usage="COMP-3"),
            _e(5, "H1", "S9(5)"),
        ]
    )
    assert result.ok
    assert _lengths(result) == {"G": 6, "G1": 2, "G2": 4, "H": 3, "H1": 3}
    assert {i.name: i.usage for i in result.items}["G2"] == "COMP"


def test_level_01_items_follow_each_other_and_01_redefines_may_be_larger():
    # GnuCOBOL: R3 REDEFINES R2 has length 6 although R2 is 3 (allowed at 01).
    result = layout(
        [
            _e(1, "R1", "X(4)"),
            _e(1, "R2", "X(3)"),
            _e(1, "R3", "X(6)", redefines="R2"),
            _e(77, "S1", "9(4)"),
        ]
    )
    assert result.ok
    assert [(i.name, i.offset, i.length) for i in result.items] == [
        ("R1", 0, 4),
        ("R2", 4, 3),
        ("R3", 4, 6),
        ("S1", 10, 4),
    ]


def test_record_layouts_use_paths_and_record_relative_offsets():
    result = layout(
        [
            _e(1, "PAD", "X(5)"),
            _e(1, "REC"),
            _e(5, "ID", "9(4)"),
            _e(5, "ALT", "X(4)", redefines="ID"),
            _e(77, "LOOSE", "X"),
        ]
    )
    assert [r.name for r in result.records] == ["PAD", "REC"]  # 77 is not a record
    rec = result.records[1]
    assert rec.length == 4  # ALT overlays ID
    assert [(f.path, f.offset, f.is_group, f.redefines) for f in rec.fields] == [
        ("REC", 0, True, None),
        ("REC.ID", 0, False, None),
        ("REC.ALT", 0, False, "REC.ID"),
    ]


def test_88_levels_become_conditions_without_storage():
    yes = StrLit(value="Y")
    result = layout([_e(1, "FLAG", "X"), _e(88, "IS-YES", values=(yes,))])
    assert result.ok
    assert [i.name for i in result.items] == ["FLAG"]
    cond = result.conditions[0]
    assert (cond.name, cond.field, cond.values) == ("IS-YES", result.items[0].id, [yes])


def test_value_and_section_are_carried():
    value = StrLit(value="HI")
    result = layout([_e(1, "L", "X(2)", value=value, section="LINKAGE")])
    assert (result.items[0].value, result.items[0].section) == (value, "LINKAGE")


# ---------------------------------------------------------------- errors (GnuCOBOL messages)


@pytest.mark.parametrize(
    ("entries", "code", "message"),
    [
        (
            [_e(1, "R1"), _e(5, "A", "X(2)"), _e(5, "B", "X(5)", redefines="A")],
            "CS3004",
            "size of 'B' larger than size of 'A'",
        ),
        (
            [_e(1, "E2"), _e(5, "A", "X"), _e(5, "B", "X"), _e(5, "C", "X", redefines="A")],
            "CS3004",
            "REDEFINES must follow the original definition",
        ),
        ([_e(1, "E7", "X", redefines="NOPE")], "CS3004", "'NOPE' is not defined"),
        (
            [
                _e(1, "R"),
                _e(5, "A", "X(4)"),
                _e(5, "B", "X(2)", redefines="A"),
                _e(5, "C", "X", redefines="B"),
            ],
            "CS3004",
            "'B' is not the original definition",
        ),
        ([_e(1, "E2"), _e(5, "E2D")], "CS3003", "PICTURE clause required for 'E2D'"),
        ([_e(77, "E6")], "CS3003", "PICTURE clause required for 'E6'"),
        (
            [_e(1, "E3", "X"), _e(5, "E4", "9")],
            "CS3003",
            "group item 'E3' cannot have PICTURE clause",
        ),
        ([_e(1, "E", "X", usage="COMP")], "CS3003", "PICTURE clause not compatible with USAGE COMP"),
        ([_e(1, "E", "9(19)", usage="COMP")], "CS3003", "binary field cannot be larger than 18 digits"),
        ([_e(77, "S", "X"), _e(5, "T", "X")], "CS3002", "level number must begin with 01 or 77"),
        ([_e(5, "T", "X")], "CS3002", "level number must begin with 01 or 77"),
        (
            [_e(1, "A"), _e(10, "B", "X"), _e(5, "C", "X")],
            "CS3002",
            "no previous data item of level 05",
        ),
        ([_e(1, "A"), _e(5, "B", "X"), _e(66, "R")], "CS9001", "unsupported: RENAMES (level 66)"),
        ([_e(1, "A"), _e(5, "B", "X", occurs=0)], "CS9001", "unsupported: OCCURS 0 TIMES"),
        ([_e(1, "A", "SX")], "CS3001", "A or X cannot follow S"),
    ],
)
def test_layout_errors(entries: list[DataEntry], code: str, message: str) -> None:
    result = layout(entries)
    assert not result.ok
    assert (result.diagnostics[0].code, result.diagnostics[0].message) == (code, message)


def test_errors_never_crash_and_items_stay_valid():
    result = layout([_e(1, "A"), _e(5, "B"), _e(5, "C", "SX"), _e(88, "D")])
    assert _codes(result) == ["CS3003", "CS3001"]
    assert all(i.length >= 1 for i in result.items)


@pytest.mark.parametrize(
    "raw", ["X(1000000000)", "9(1000000000)", "X(" + "9" * 5000 + ")", "X(40000)X(40000)"]
)
def test_huge_pic_repeat_is_rejected_before_expansion(raw: str) -> None:
    # Issue #28: must return a diagnostic quickly, without allocating the string.
    diag = parse_pic(raw, SRC)
    assert isinstance(diag, Diagnostic)
    assert diag.code == "CS9001"


def test_pic_at_the_length_cap_is_accepted() -> None:
    assert parse_pic("X(65535)") == Pic(raw="X(65535)", category="ALPHANUMERIC", digits=65535)


def test_huge_occurs_is_rejected_without_blowing_up_layout() -> None:
    result = layout([_e(1, "TBL"), _e(5, "ITEM", "X(1000)", occurs=10_000_000)])
    assert not result.ok
    assert any(d.code == "CS9001" and str(MAX_OCCURS) in d.message for d in result.diagnostics)
    assert all(item.occurs is None for item in result.items)


def test_nested_occurs_exceeding_total_occurrences_is_rejected() -> None:
    result = layout(
        [
            _e(1, "MATRIX"),
            _e(5, "ROW", occurs=500),
            _e(10, "COL", "X", occurs=500),
        ]
    )
    assert not result.ok
    assert any(d.code == "CS9001" and str(MAX_OCCURRENCES) in d.message for d in result.diagnostics)


def test_total_working_storage_exceeding_limit_is_rejected() -> None:
    result = layout([_e(1, "BIG", "X(60000)", occurs=20)])
    assert not result.ok
    assert any(d.code == "CS9001" and str(MAX_STORAGE_BYTES) in d.message for d in result.diagnostics)
