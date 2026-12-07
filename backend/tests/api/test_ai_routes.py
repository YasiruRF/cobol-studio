"""I-04 (AI part): /api/ai/* routes, error mapping, body limit, /run 501 stub. Model mocked; no network."""

import json
import pathlib

import pytest
from fastapi.testclient import TestClient

from cobolstudio.ai.config import AiConfig
from cobolstudio.api import routes_ai
from cobolstudio.api.app import app
from cobolstudio.api.errors import MAX_BODY_BYTES
from cobolstudio.api.state import MissingContextError, Workspace
from cobolstudio.contracts.ai import Explanation, RuleCatalogue
from cobolstudio.contracts.api import ApiError
from cobolstudio.contracts.edgecase import EdgecaseRun
from cobolstudio.contracts.ir import Program
from cobolstudio.contracts.trace import Trace

EXAMPLES = pathlib.Path(__file__).resolve().parents[3] / "contracts" / "examples"


def _load(name, model):
    return model.model_validate(json.loads((EXAMPLES / f"{name}.json").read_text()))


class FakeClient:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.agents: list[str] = []

    def generate(self, *, agent, instruction, prompt, tools):
        self.agents.append(agent)
        return self.replies.pop(0)


def explanation_reply(line: int = 5) -> str:
    claim = {
        "text": "t",
        "kind": "fact",
        "citations": [{"kind": "source", "src": {"file": "LOANCALC.cbl", "line": line}}],
    }
    return json.dumps({"summary": "s", "claims": [claim], "suggested_fix": None})


def test_workspace_eviction_is_lru_and_context_is_a_copy():
    space = Workspace(max_entries=2)
    program = _load("ir.program", Program)
    space.register_program(program, {"A.cbl": "x"})
    other = program.model_copy(update={"program_id": "OTHER"})
    space.register_program(other, {"B.cbl": "z"})
    space.register_program(program, {"A.cbl": "y"})  # re-register: becomes most recent
    third = program.model_copy(update={"program_id": "THIRD"})
    space.register_program(third, {"C.cbl": "w"})  # evicts OTHER, not the recompiled program
    assert space.context(program.program_id).sources == {"A.cbl": "y"}
    with pytest.raises(MissingContextError):
        space.context("OTHER")
    space.context(program.program_id).sources["A.cbl"] = "mutated"
    assert space.context(program.program_id).sources == {"A.cbl": "y"}


@pytest.fixture
def setup(tmp_path):
    space = Workspace()
    source = "\n".join(f"       LINE {n}" for n in range(1, 31))
    program = _load("ir.program", Program)
    space.register_program(program, {"LOANCALC.cbl": source})
    space.add_trace("t1", _load("trace.run", Trace))
    space.add_run(_load("edgecase.run", EdgecaseRun))
    app.state.workspace = space
    app.dependency_overrides[routes_ai.get_config] = lambda: AiConfig(model="fake", cache_dir=str(tmp_path))
    holder = {"client": FakeClient()}
    app.dependency_overrides[routes_ai.get_model_client] = lambda: holder["client"]
    yield TestClient(app, raise_server_exceptions=False), holder
    app.dependency_overrides.clear()
    app.state.workspace = Workspace()


def body(**kw):
    base = {"target_kind": "paragraph", "target_id": "CALC-INTEREST", "program_id": "LOANCALC"}
    return {**base, **kw}


def test_explain_returns_contract_explanation(setup):
    client, holder = setup
    holder["client"] = FakeClient(explanation_reply())
    res = client.post("/api/ai/explain", json=body())
    assert res.status_code == 200
    exp = Explanation.model_validate(res.json())
    assert exp.agent == "code_analyst" and exp.claims[0].verified is True
    assert holder["client"].agents == ["code_analyst"]


def test_discrepancy_target_uses_failure_analyst(setup):
    client, holder = setup
    holder["client"] = FakeClient(explanation_reply())
    res = client.post(
        "/api/ai/explain",
        json=body(target_kind="discrepancy", target_id="d-0001", run_id=_run_id()),
    )
    assert res.status_code == 200 and res.json()["agent"] == "failure_analyst"


def _run_id() -> str:
    return _load("edgecase.run", EdgecaseRun).run_id


@pytest.mark.parametrize(
    "extra",
    [{"program_id": "NOPE"}, {"trace_id": "missing"}, {"run_id": "missing"}],
)
def test_explain_unknown_ids_are_404_api_errors(setup, extra):
    client, _ = setup
    res = client.post("/api/ai/explain", json=body(**extra))
    assert res.status_code == 404
    assert ApiError.model_validate(res.json()).code == "CONTEXT_NOT_FOUND"


def test_explain_ai_failures_map_to_api_errors(setup):
    client, holder = setup
    holder["client"] = FakeClient("bad", "still bad")
    res = client.post("/api/ai/explain", json=body())
    assert res.status_code == 502 and res.json()["code"] == "AI_BAD_OUTPUT"

    app.dependency_overrides[routes_ai.get_config] = lambda: AiConfig(
        model="fake", cache_dir="unused", use_cache_only=True
    )
    res = client.post("/api/ai/explain", json=body())
    assert res.status_code == 503 and res.json()["code"] == "AI_CACHE_MISS"


def test_upstream_failure_is_502_without_details(setup):
    client, holder = setup

    class Down:
        def generate(self, **_):
            from cobolstudio.ai.llm import AiUpstreamError

            raise AiUpstreamError("ConnectionError")

    holder["client"] = Down()
    res = client.post("/api/ai/explain", json=body())
    assert res.status_code == 502 and res.json()["code"] == "AI_UPSTREAM_ERROR"
    assert "ConnectionError" not in res.text


def test_rules_route(setup):
    client, holder = setup
    cite = {"kind": "source", "src": {"file": "LOANCALC.cbl", "line": 3}}
    holder["client"] = FakeClient(json.dumps({"rules": [{"statement": "r", "citations": [cite]}]}))
    res = client.post("/api/ai/rules", json={"program_id": "LOANCALC", "paragraphs": ["CALC-INTEREST"]})
    assert res.status_code == 200
    cat = RuleCatalogue.model_validate(res.json())
    assert [r.id for r in cat.rules] == ["rule-CALC-INTEREST-1"]

    res = client.post("/api/ai/rules", json={"program_id": "LOANCALC", "paragraphs": ["NOPE"]})
    assert res.status_code == 404


def test_explain_unknown_target_is_404_and_makes_no_model_call(setup):
    client, holder = setup
    res = client.post("/api/ai/explain", json=body(target_id="NOPE"))
    assert res.status_code == 404 and res.json()["code"] == "CONTEXT_NOT_FOUND"
    assert holder["client"].agents == []


def test_rules_response_flags_unverified_rules(setup):
    client, holder = setup
    good = {"kind": "source", "src": {"file": "LOANCALC.cbl", "line": 3}}
    bad = {"kind": "source", "src": {"file": "LOANCALC.cbl", "line": 999}}
    rules = [{"statement": "ok", "citations": [good]}, {"statement": "fake", "citations": [bad]}]
    holder["client"] = FakeClient(json.dumps({"rules": rules}))
    res = client.post("/api/ai/rules", json={"program_id": "LOANCALC", "paragraphs": ["CALC-INTEREST"]})
    assert [r["verified"] for r in res.json()["rules"]] == [True, False]


def test_validation_error_is_api_error_without_trace(setup):
    client, _ = setup
    res = client.post("/api/ai/explain", json={"target_kind": "bogus"})
    assert res.status_code == 422
    err = ApiError.model_validate(res.json())
    assert err.code == "INVALID_REQUEST" and "Traceback" not in res.text


def test_oversized_body_is_413(setup):
    client, _ = setup
    big = {"question": "x" * (MAX_BODY_BYTES + 10), **body()}
    res = client.post("/api/ai/explain", json=big)
    assert res.status_code == 413 and res.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_chunked_oversized_body_is_413(setup):
    client, _ = setup

    def chunks():
        for _ in range(3):
            yield b"x" * (MAX_BODY_BYTES // 2)

    res = client.post("/api/ai/explain", content=chunks(), headers={"content-type": "application/json"})
    assert res.status_code == 413


def test_unhandled_error_hides_details(setup):
    client, holder = setup

    class Boom:
        def generate(self, **_):
            raise RuntimeError("secret internals")

    holder["client"] = Boom()
    res = client.post("/api/ai/explain", json=body())
    assert res.status_code == 500 and res.json()["code"] == "INTERNAL_ERROR"
    assert "secret" not in res.text


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/api/run", {"source": {"files": {"A.cbl": ""}, "main": "A.cbl"}}),
    ],
)
def test_core_routes_answer_501_until_core_lands(setup, path, payload):
    client, _ = setup
    res = client.post(path, json=payload)
    assert res.status_code == 501 and res.json()["code"] == "NOT_IMPLEMENTED"


BROKEN = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. BROKEN.
       PROCEDURE DIVISION.
           MOVE 1 TO NOPE.
           STOP RUN.
"""


def test_error_from_failed_compile_can_be_explained(setup):
    client, holder = setup
    res = client.post(
        "/api/compile", json={"source": {"main": "broken.cbl", "files": {"broken.cbl": BROKEN}}}
    )
    assert res.status_code == 200 and res.json()["ok"] is False
    code = next(d["code"] for d in res.json()["diagnostics"] if d["severity"] == "error")
    holder["client"] = FakeClient(explanation_reply())
    res = client.post(
        "/api/ai/explain", json=body(target_kind="diagnostic", target_id=code, program_id="BROKEN")
    )
    assert res.status_code == 200, res.json()
    assert Explanation.model_validate(res.json()).target_id == code
