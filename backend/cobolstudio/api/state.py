"""In-memory workspace: what compile/run/edgecase produced, so AI routes can ground on it by id.

The AI request contracts carry only ids (program_id, trace_id, run_id). The compile/run/edgecase routes
register their results here; the AI routes read them back. Process-local and bounded.

Every entry belongs to a browser session (`scoped`), so two visitors who compile the same PROGRAM-ID
never see or replace each other's program.
"""

from __future__ import annotations

import copy
from collections import OrderedDict
from threading import Lock

from cobolstudio.ai.tools import GroundingContext
from cobolstudio.contracts.common import Diagnostic
from cobolstudio.contracts.edgecase import EdgecaseRun, Mapping
from cobolstudio.contracts.ir import Program
from cobolstudio.contracts.trace import Trace

MAX_ENTRIES = 64
MAX_TRACE_EVENTS = 200_000


class MissingContextError(LookupError):
    """An id in the request does not match anything registered."""


class Workspace:
    def __init__(
        self,
        max_entries: int = MAX_ENTRIES,
        max_trace_events: int = MAX_TRACE_EVENTS,
    ) -> None:
        self._max = max_entries
        self._max_trace_events = max_trace_events
        self._session = ""
        self._lock = Lock()
        self._programs: OrderedDict[tuple[str, str], GroundingContext] = OrderedDict()
        self._traces: OrderedDict[tuple[str, str], Trace] = OrderedDict()
        self._runs: OrderedDict[tuple[str, str], tuple[EdgecaseRun, Mapping | None]] = OrderedDict()

    def scoped(self, session: str) -> Workspace:
        """A view for one session. It shares the stores, the lock and the entry limit with this one."""
        view = copy.copy(self)
        view._session = session
        return view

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
            self._programs[self._session, key] = ctx
            self._programs.move_to_end((self._session, key))
            self._trim(self._programs)

    def add_trace(self, trace_id: str, trace: Trace) -> None:
        with self._lock:
            self._traces[self._session, trace_id] = trace
            self._traces.move_to_end((self._session, trace_id))
            self._trim(self._traces)
            total = sum(len(t.events) for t in self._traces.values())
            while len(self._traces) > 1 and total > self._max_trace_events:
                _, evicted = self._traces.popitem(last=False)
                total -= len(evicted.events)

    def add_run(self, run: EdgecaseRun, mapping: Mapping | None = None) -> None:
        with self._lock:
            self._runs[self._session, run.run_id] = (run, mapping)
            self._runs.move_to_end((self._session, run.run_id))
            self._trim(self._runs)

    def context(
        self, program_id: str, trace_id: str | None = None, run_id: str | None = None
    ) -> GroundingContext:
        """Build a grounding context for one request. Raises MissingContextError for unknown ids."""
        with self._lock:
            base = self._programs.get((self._session, program_id))
            if base is None:
                raise MissingContextError(f"unknown program_id: {program_id}")
            ctx = GroundingContext(
                sources=dict(base.sources), program=base.program, diagnostics=list(base.diagnostics)
            )
            if trace_id is not None:
                trace = self._traces.get((self._session, trace_id))
                if trace is None:
                    raise MissingContextError(f"unknown trace_id: {trace_id}")
                ctx.trace = trace
            if run_id is not None:
                entry = self._runs.get((self._session, run_id))
                if entry is None:
                    raise MissingContextError(f"unknown run_id: {run_id}")
                ctx.run, ctx.mapping = entry
            return ctx
