"""Record layout: a copybook / 01-level record as EDGECASE sees it.

Produced by the compiler's data-division pass (core), consumed by EDGECASE
(generator, codec, COBOL adapter) and the UI (byte inspector).
"""

from __future__ import annotations

from pydantic import Field

from .common import CONTRACTS_VERSION, Pic, SrcLoc, Strict, Usage


class LayoutField(Strict):
    path: str = Field(description="Dotted path from the record root, e.g. 'LOAN-REC.BALANCE'")
    name: str
    level: int = Field(ge=1, le=49)
    offset: int = Field(ge=0, description="Byte offset from the START OF THE RECORD")
    length: int = Field(ge=1, description="Byte length of ONE occurrence")
    usage: Usage = "DISPLAY"
    pic: Pic | None = Field(default=None, description="None for group items")
    occurs: int | None = Field(default=None, ge=1)
    redefines: str | None = Field(default=None, description="path of redefined field")
    is_group: bool = False
    src: SrcLoc | None = None


class RecordLayout(Strict):
    layout_version: str = CONTRACTS_VERSION
    name: str = Field(description="01-level record name, e.g. 'LOAN-REC'")
    length: int = Field(ge=1, description="Total record length in bytes")
    fields: list[LayoutField] = Field(min_length=1)
    src: SrcLoc | None = None
