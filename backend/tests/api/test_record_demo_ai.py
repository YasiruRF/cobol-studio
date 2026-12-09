"""I-06: the demo recorder fills the AI cache and every demo request replays offline.

The model is faked and the COBOL reference is swapped for the fixed Python port, so no network
or docker is needed. Replay runs in a fresh workspace, so run_id differs from the recording.
"""

import importlib.util
import json
from pathlib import Path

import pytest

from cobolstudio.api.app import app
from cobolstudio.api.routes_ai import get_model_client
from cobolstudio.api.state import Workspace

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "record_demo_ai.py"


class FakeClient:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, *, agent, instruction, prompt, tools):
        self.calls += 1
        return json.dumps({"summary": "Recorded answer.", "claims": [], "rules": []})


@pytest.fixture
def recorder(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("record_demo_ai", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fixed = {"name": "fixed", "kind": "command", "command": ["python", "samples/loancalc/loancalc_fixed.py"]}
    monkeypatch.setitem(module.EDGECASE, "reference", fixed)
    monkeypatch.setenv("COBOLSTUDIO_AI_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("COBOLSTUDIO_AI_CACHE_ONLY", "0")  # replay() sets it; restored after the test
    client = FakeClient()
    app.dependency_overrides[get_model_client] = lambda: client
    yield module, client
    app.dependency_overrides.pop(get_model_client, None)
    app.state.workspace = Workspace()


def test_recorded_demo_replays_from_cache_only(recorder):
    module, client = recorder
    assert module.replay(cache_only=False) == 0
    recorded = client.calls
    assert recorded >= 3  # step 2 explain, step 4 rules, at least one step 6 explain
    assert module.replay(cache_only=True) == 0
    assert client.calls == recorded  # nothing went to the model


def test_empty_cache_fails_in_cache_only_mode(recorder):
    module, client = recorder
    assert module.replay(cache_only=True) > 0
    assert client.calls == 0
