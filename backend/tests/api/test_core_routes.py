"""I-04: /api/compile (C-06), /api/run (C-07) and /api/layout (C-03) call core and feed the Workspace."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cobolstudio.api.app import app
from cobolstudio.api.routes_core import MAX_RUN_STEPS
from cobolstudio.api.state import MissingContextError, Workspace
from cobolstudio.contracts.api import ApiError, LayoutResponse, RunResponse
from cobolstudio.contracts.ir import CompileResult
from cobolstudio.contracts.trace import RunOutcome, Trace, TraceEvent

SAMPLES = Path(__file__).resolve().parents[3] / "samples"

REC = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. RECS.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  LOAN-REC.
           05  BALANCE     PIC S9(7)V99.
           05  RATE        PIC V9(4) COMP-3.
       01  WS-FLAG         PIC X.
       PROCEDURE DIVISION.
       MAIN-PARA.
           STOP RUN.
"""


@pytest.fixture
def client():
    app.state.workspace = Workspace()
    yield TestClient(app, raise_server_exceptions=False)
    app.state.workspace = Workspace()


def bundle(name: str, text: str) -> dict:
    return {"files": {name: text}, "main": name}


def test_compile_returns_ir_and_registers_program(client):
    text = (SAMPLES / "hello" / "HELLO.cbl").read_text()
    res = client.post("/api/compile", json={"source": bundle("HELLO.cbl", text)})
    assert res.status_code == 200
    result = CompileResult.model_validate(res.json())
    assert result.ok and result.program is not None
    assert result.program.program_id == "HELLO"
    ctx = app.state.workspace.context("HELLO")
    assert ctx.sources == {"HELLO.cbl": text}
    assert ctx.program == result.program


def test_compile_error_is_200_and_registered_without_ir(client):
    bad = (
        "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. BAD.\n"
        "       PROCEDURE DIVISION.\n           MOVE.\n"
    )
    res = client.post("/api/compile", json={"source": bundle("BAD.cbl", bad)})
    assert res.status_code == 200
    result = CompileResult.model_validate(res.json())
    assert not result.ok and result.program is None
    assert any(d.severity == "error" for d in result.diagnostics)
    ctx = app.state.workspace.context("BAD")  # registered so its errors can be explained
    assert ctx.program is None and ctx.diagnostics == result.diagnostics


def test_layout_returns_record_case_insensitively(client):
    res = client.post("/api/layout", json={"source": bundle("RECS.cbl", REC), "record": "loan-rec"})
    assert res.status_code == 200
    out = LayoutResponse.model_validate(res.json())
    assert out.layout is not None and out.layout.name == "LOAN-REC"
    assert [f.name for f in out.layout.fields if not f.is_group] == ["BALANCE", "RATE"]
    assert out.layout.length == 9 + 3


def test_layout_unknown_record_lists_known_ones(client):
    res = client.post("/api/layout", json={"source": bundle("RECS.cbl", REC), "record": "NOPE"})
    out = LayoutResponse.model_validate(res.json())
    assert out.layout is None
    diag = out.diagnostics[-1]
    assert diag.code == "CS3010" and diag.severity == "error"
    assert "LOAN-REC" in (diag.hint or "")


def test_layout_on_unparseable_source_returns_diagnostics_only(client):
    res = client.post("/api/layout", json={"source": bundle("X.cbl", "       GARBAGE.\n"), "record": "R"})
    assert res.status_code == 200
    out = LayoutResponse.model_validate(res.json())
    assert out.layout is None and out.diagnostics


LOOP = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOOPER.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  N  PIC 9 VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM BUMP UNTIL N > 9.
           STOP RUN.
       BUMP.
           MOVE 1 TO N.
"""


def test_run_returns_trace_and_registers_it(client):
    text = (SAMPLES / "hello" / "HELLO.cbl").read_text()
    res = client.post("/api/run", json={"source": bundle("HELLO.cbl", text)})
    assert res.status_code == 200
    out = RunResponse.model_validate(res.json())
    assert out.trace.executor == "interpreter" and out.trace.program_id == "HELLO"
    assert out.trace.outcome.status == "completed"
    ctx = app.state.workspace.context("HELLO", trace_id=out.trace_id)  # explain can ground on it
    assert ctx.trace == out.trace


ECHO = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. ECHO.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-NAME  PIC X(5).
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT WS-NAME.
           DISPLAY WS-NAME.
           STOP RUN.
"""


def test_run_feeds_stdin_to_accept(client):
    res = client.post("/api/run", json={"source": bundle("ECHO.cbl", ECHO), "stdin": ["HELLO"]})
    assert res.status_code == 200
    out = RunResponse.model_validate(res.json())
    assert out.trace.outcome.status == "completed"
    assert out.trace.outcome.stdout.startswith("HELLO")


def test_run_trace_ids_are_unique(client):
    text = (SAMPLES / "hello" / "HELLO.cbl").read_text()
    req = {"source": bundle("HELLO.cbl", text)}
    ids = {client.post("/api/run", json=req).json()["trace_id"] for _ in range(3)}
    assert len(ids) == 3


def test_run_compile_error_is_422_with_diagnostics(client):
    bad = (
        "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. BAD.\n"
        "       PROCEDURE DIVISION.\n           MOVE.\n"
    )
    res = client.post("/api/run", json={"source": bundle("BAD.cbl", bad)})
    assert res.status_code == 422
    err = ApiError.model_validate(res.json())
    assert err.code == "COMPILE_FAILED" and any(d.severity == "error" for d in err.diagnostics)
    assert app.state.workspace.context("BAD").program is None  # still explainable


def test_run_step_limit_is_an_outcome_not_an_http_error(client):
    res = client.post("/api/run", json={"source": bundle("LOOPER.cbl", LOOP), "step_limit": 50})
    assert res.status_code == 200
    out = RunResponse.model_validate(res.json())
    assert out.trace.outcome.status == "step_limit"
    assert out.trace.outcome.steps <= 50


def test_run_refuses_step_limit_above_server_maximum(client):
    text = (SAMPLES / "hello" / "HELLO.cbl").read_text()
    req = {"source": bundle("HELLO.cbl", text), "step_limit": MAX_RUN_STEPS + 1}
    res = client.post("/api/run", json=req)
    assert res.status_code == 422 and res.json()["code"] == "STEP_LIMIT_TOO_HIGH"


def test_sessions_do_not_share_programs(client):
    def compile_as(session: str, paragraph: str) -> None:
        text = (
            ">>SOURCE FORMAT FREE\nIDENTIFICATION DIVISION.\nPROGRAM-ID. SHARED.\n"
            f"PROCEDURE DIVISION.\n{paragraph}.\n    STOP RUN.\n"
        )
        source = {"files": {"SHARED.cbl": text}, "main": "SHARED.cbl"}
        res = client.post("/api/compile", json={"source": source}, headers={"X-Studio-Session": session})
        assert res.json()["ok"], res.text

    compile_as("a", "PARA-A")
    compile_as("b", "PARA-B")
    space = app.state.workspace
    assert [p.name for p in space.scoped("a").context("SHARED").program.paragraphs] == ["PARA-A"]
    assert [p.name for p in space.scoped("b").context("SHARED").program.paragraphs] == ["PARA-B"]
    with pytest.raises(MissingContextError):
        space.scoped("c").context("SHARED")


def _dummy_trace(count: int) -> Trace:
    events = [TraceEvent(step=i, para="MAIN", op="MOVE") for i in range(count)]
    return Trace(
        program_id="T",
        executor="interpreter",
        granularity="instruction",
        events=events,
        outcome=RunOutcome(status="completed", exit_code=0, steps=count),
    )


def test_workspace_evicts_oldest_traces_when_event_budget_exceeded():
    space = Workspace(max_entries=10, max_trace_events=10)
    a = space.scoped("a")
    b = space.scoped("b")
    a.register_program(None, {"T.cbl": ""}, program_id="T")
    b.register_program(None, {"T.cbl": ""}, program_id="T")

    a.add_trace("t1", _dummy_trace(6))
    b.add_trace("t2", _dummy_trace(6))
    # Total would be 12 > 10: oldest trace (t1 from session a) is evicted.
    with pytest.raises(MissingContextError):
        a.context("T", trace_id="t1")
    assert b.context("T", trace_id="t2").trace is not None

    # A single trace larger than the budget is still retained so the caller can explain it.
    a.add_trace("t3", _dummy_trace(15))
    with pytest.raises(MissingContextError):
        b.context("T", trace_id="t2")
    assert a.context("T", trace_id="t3").trace is not None
