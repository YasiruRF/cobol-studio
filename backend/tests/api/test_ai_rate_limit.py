"""I-06: /api/ai/* answers 429 AI_RATE_LIMITED over the limit, and cached answers bypass the limit."""

import json
import pathlib

import pytest
from fastapi.testclient import TestClient

from cobolstudio.ai.config import AiConfig
from cobolstudio.ai.ratelimit import RateLimitedClient, RateLimiter
from cobolstudio.api import routes_ai
from cobolstudio.api.app import app
from cobolstudio.api.state import Workspace
from cobolstudio.contracts.ir import Program

EXAMPLES = pathlib.Path(__file__).resolve().parents[3] / "contracts" / "examples"


class Counting:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, *, agent, instruction, prompt, tools):
        self.calls += 1
        claim = {
            "text": "t",
            "kind": "fact",
            "citations": [{"kind": "source", "src": {"file": "LOANCALC.cbl", "line": 5}}],
        }
        return json.dumps({"summary": "s", "claims": [claim], "suggested_fix": None})


@pytest.fixture
def client(tmp_path):
    space = Workspace()
    program = Program.model_validate(json.loads((EXAMPLES / "ir.program.json").read_text()))
    space.register_program(program, {"LOANCALC.cbl": "\n".join(f"       LINE {n}" for n in range(1, 31))})
    app.state.workspace = space
    model = Counting()
    limited = RateLimitedClient(model, RateLimiter(requests_per_minute=1, max_concurrency=1))
    app.dependency_overrides[routes_ai.get_config] = lambda: AiConfig(model="fake", cache_dir=str(tmp_path))
    app.dependency_overrides[routes_ai.get_model_client] = lambda: limited
    yield TestClient(app, raise_server_exceptions=False), model
    app.dependency_overrides.clear()
    app.state.workspace = Workspace()


def _explain(target: str) -> dict:
    return {"target_kind": "paragraph", "target_id": target, "program_id": "LOANCALC"}


def test_over_the_limit_is_429_and_cache_hits_are_free(client):
    http, model = client
    assert http.post("/api/ai/explain", json=_explain("CALC-INTEREST")).status_code == 200
    # Same request again: served from the cache, no model call, no token needed.
    assert http.post("/api/ai/explain", json=_explain("CALC-INTEREST")).status_code == 200
    assert model.calls == 1
    # A new request needs a live call, but the 1/min budget is spent.
    res = http.post("/api/ai/explain", json=_explain("MAIN-PARA"))
    assert res.status_code == 429 and res.json()["code"] == "AI_RATE_LIMITED"
    assert model.calls == 1


def test_default_client_is_rate_limited_and_shared():
    config = AiConfig(model="fake", requests_per_minute=7, max_concurrency=3)
    first = routes_ai.get_model_client(config)
    assert isinstance(first, RateLimitedClient)
    assert routes_ai.shared_limiter(config) is routes_ai.shared_limiter(config)
