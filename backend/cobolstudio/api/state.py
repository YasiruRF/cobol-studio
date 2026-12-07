"""In-memory workspace: what compile/run/edgecase produced, so AI routes can ground on it by id.

The AI request contracts carry only ids (program_id, trace_id, run_id). The compile/run/edgecase routes
register their results here; the AI routes read them back. Process-local and bounded.
"""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from cobolstudio.ai.tools import GroundingContext
from cobolstudio.contracts.common import Diagnostic
from cobolstudio.contracts.edgecase import EdgecaseRun, Mapping
from cobolstudio.contracts.ir import Program
from cobolstudio.contracts.trace import Trace

MAX_ENTRIES = 64


class MissingContextError(LookupError):
    """An id in the request does not match anything registered."""


class Workspace:
    def __init__(self, max_entries: int = MAX_ENTRIES) -> None:
        self._max = max_entries
        self._lock = Lock()
        self._programs: OrderedDict[str, GroundingContext] = OrderedDict()
        self._traces: OrderedDict[str, Trace] = OrderedDict()
        self._runs: OrderedDict[str, tuple[EdgecaseRun, Mapping | None]] = OrderedDict()

    def _trim(self, store: OrderedDict) -> None:
        while len(store) > self._max:
            store.popitem(last=False)

    def register_program(
        self,
        program: Program | None,
        sources: dict[str, str],
        diagnostics: list[Diagnostic] | None = None,
        program_id: str | None = None,
    ) -> None:
        """Register a compile. A failed compile has no IR: pass program=None and a program_id."""
        key = program.program_id if program is not None else program_id
        if key is None:
            raise ValueError("program_id is required when program is None")
        ctx = GroundingContext(sources=dict(sources), program=program, diagnostics=list(diagnostics or []))
        with self._lock:
            self._programs[key] = ctx
            self._programs.move_to_end(key)
            self._trim(self._programs)

    def add_trace(self, trace_id: str, trace: Trace) -> None:
        with self._lock:
            self._traces[trace_id] = trace
            self._traces.move_to_end(trace_id)
            self._trim(self._traces)

    def add_run(self, run: EdgecaseRun, mapping: Mapping | None = None) -> None:
        with self._lock:
            self._runs[run.run_id] = (run, mapping)
            self._runs.move_to_end(run.run_id)
            self._trim(self._runs)

    def context(
        self, program_id: str, trace_id: str | None = None, run_id: str | None = None
    ) -> GroundingContext:
        """Build a grounding context for one request. Raises MissingContextError for unknown ids."""
        with self._lock:
            base = self._programs.get(program_id)
            if base is None:
                raise MissingContextError(f"unknown program_id: {program_id}")
            ctx = GroundingContext(
                sources=dict(base.sources), program=base.program, diagnostics=list(base.diagnostics)
            )
            if trace_id is not None:
                trace = self._traces.get(trace_id)
                if trace is None:
                    raise MissingContextError(f"unknown trace_id: {trace_id}")
                ctx.trace = trace
            if run_id is not None:
                entry = self._runs.get(run_id)
                if entry is None:
                    raise MissingContextError(f"unknown run_id: {run_id}")
                ctx.run, ctx.mapping = entry
            return ctx
