"""Execution trace: emitted by the interpreter (or GnuCOBOL fallback), consumed
by the Simulator, Visualiser, EDGECASE drill-down and the AI agents.

Rewind = index into `events`. Every event lists only the fields it changed.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import CONTRACTS_VERSION, DecimalStr, HexStr, SrcLoc, Strict


class FieldChange(Strict):
    field: str = Field(description="DataItem id")
    name: str
    before_hex: HexStr
    after_hex: HexStr
    before_value: DecimalStr | str | None = None
    after_value: DecimalStr | str | None = None


class TraceEvent(Strict):
    step: int = Field(ge=0)
    src: SrcLoc | None = None
    para: str
    block: str | None = Field(default=None, description="None at paragraph granularity")
    instr_index: int | None = Field(default=None, ge=-1, description="-1 = terminator")
    op: str = Field(description="IR op, e.g. 'COMPUTE', 'BRANCH', or 'PARA_ENTER' for paragraph traces")
    branch_taken: bool | None = None
    size_error: bool = False
    changes: list[FieldChange] = []
    stdout: str | None = Field(default=None, description="Text DISPLAYed by this step")
    call_depth: int = Field(default=0, ge=0)


RunStatus = Literal["completed", "runtime_error", "step_limit", "timeout", "compile_error"]


class RuntimeErr(Strict):
    code: str
    message: str
    src: SrcLoc | None = None


class RunOutcome(Strict):
    status: RunStatus
    exit_code: int | None = None
    stdout: str = ""
    error: RuntimeErr | None = None
    steps: int = Field(default=0, ge=0)


class Trace(Strict):
    trace_version: str = CONTRACTS_VERSION
    program_id: str
    executor: Literal["interpreter", "gnucobol"]
    granularity: Literal["instruction", "paragraph"]
    initial_storage_hex: HexStr | None = Field(default=None, description="Storage before step 0")
    events: list[TraceEvent] = []
    outcome: RunOutcome
