"""I-04: /api/compile (C-06) and /api/layout (C-03) call core and feed the Workspace."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cobolstudio.api.app import app
from cobolstudio.api.state import Workspace
from cobolstudio.contracts.api import LayoutResponse
from cobolstudio.contracts.ir import CompileResult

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
