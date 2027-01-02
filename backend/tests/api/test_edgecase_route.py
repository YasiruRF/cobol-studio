"""I-04: /api/edgecase/run (E-05) runs allowed adapters only and registers the run in the Workspace."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cobolstudio.ai.config import AiConfig
from cobolstudio.api import guard, routes_ai, routes_core
from cobolstudio.api.app import app
from cobolstudio.api.state import Workspace
from cobolstudio.contracts.edgecase import EdgecaseRun

ROOT = Path(__file__).resolve().parents[3]
MAPPING = json.loads((ROOT / "samples" / "loancalc" / "mapping.json").read_text())
BUGGY = "samples/loancalc/loancalc.py"
FIXED = "samples/loancalc/loancalc_fixed.py"


class FakeClient:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)

    def generate(self, *, agent, instruction, prompt, tools):
        return self.replies.pop(0)


@pytest.fixture
def setup(tmp_path):
    space = Workspace()
    app.state.workspace = space
    holder = {"client": FakeClient(), "config": AiConfig(model="fake", cache_dir=str(tmp_path))}
    app.dependency_overrides[routes_ai.get_config] = lambda: holder["config"]
    app.dependency_overrides[routes_ai.get_model_client] = lambda: holder["client"]
    yield TestClient(app, raise_server_exceptions=False), holder, space
    app.dependency_overrides.clear()
    app.state.workspace = Workspace()


def command(script: str, **extra) -> dict:
    return {"name": Path(script).name, "kind": "command", "command": ["python", script], **extra}


def body(reference: dict, candidate: dict, **extra) -> dict:
    return {"reference": reference, "candidate": candidate, "mapping": MAPPING, "max_cases": 30, **extra}


def test_buggy_port_disagrees_with_reference_and_run_is_registered(setup):
    client, _, space = setup
    res = client.post("/api/edgecase/run", json=body(command(FIXED), command(BUGGY)))
    assert res.status_code == 200, res.text
    run = EdgecaseRun.model_validate(res.json())
    assert run.summary.total == len(run.cases) <= 30
    assert run.summary.mismatched > 0
    classes = {d.klass for r in run.results for d in r.discrepancies}
    assert {"ROUNDING", "SIGN"} <= classes
    # The specs are echoed as sent, not as executed (no host interpreter path or repo root).
    assert run.candidate.command == ["python", BUGGY] and run.candidate.cwd is None
    space.register_program(None, {"LOANCALC.cbl": ""}, program_id="LOANCALC")
    assert space.context("LOANCALC", run_id=run.run_id).run == run


def test_fixed_port_matches_itself(setup):
    client, _, _ = setup
    res = client.post("/api/edgecase/run", json=body(command(FIXED), command(FIXED)))
    assert res.status_code == 200, res.text
    summary = res.json()["summary"]
    assert summary["mismatched"] == 0 and summary["errored"] == 0


@pytest.mark.parametrize(
    "adapter",
    [
        {"name": "x", "kind": "command", "command": ["bash", "-c", "echo hi"]},
        {"name": "x", "kind": "command", "command": ["python", "-c", "print(1)"]},
        {"name": "x", "kind": "command", "command": ["python", FIXED, "--extra"]},
        {"name": "x", "kind": "command", "command": ["python", "samples/../backend/x.py"]},
        {"name": "x", "kind": "command", "command": ["python", "C:/samples/x.py"]},
        {"name": "x", "kind": "command", "command": ["python", "/etc/x.py"]},
        {"name": "x", "kind": "command", "command": ["python", "samples/nope/missing.py"]},
        {"name": "x", "kind": "command", "command": ["python", "samples/loancalc/mapping.json"]},
        command(FIXED, cwd="/tmp"),
        {"name": "x", "kind": "cobol"},
        {
            "name": "x",
            "kind": "cobol",
            "cobol": {"program": "backend/x.cbl", "input_record": "A", "output_record": "B"},
        },
        {
            "name": "x",
            "kind": "cobol",
            "cobol": {
                "program": "samples/loancalc/LOANCALC.cbl",
                "copybook_dirs": ["../etc"],
                "input_record": "A",
                "output_record": "B",
            },
        },
    ],
)
def test_adapters_outside_samples_are_refused(setup, adapter):
    client, _, _ = setup
    res = client.post("/api/edgecase/run", json=body(command(FIXED), adapter))
    assert res.status_code == 400 and res.json()["code"] == "ADAPTER_NOT_ALLOWED"


def test_ai_cases_run_through_the_comparator(setup):
    client, holder, _ = setup
    proposal = {
        "cases": [
            {
                "rule": "tie",
                "description": "rounding tie",
                "inputs": {"balance": "1000.50", "rate": "0.005", "days_late": "0"},
            },
            {"rule": "bad", "inputs": {"nope": "1"}},
        ]
    }
    holder["client"] = FakeClient(json.dumps(proposal))
    res = client.post(
        "/api/edgecase/run", json=body(command(FIXED), command(BUGGY), include_ai_cases=True, max_cases=5)
    )
    assert res.status_code == 200, res.text
    run = EdgecaseRun.model_validate(res.json())
    assert len(run.cases) == 5
    ai = [c for c in run.cases if c.origin == "ai_suggested"]
    assert [c.id for c in ai] == ["ai-1"]
    assert any(r.case_id == "ai-1" for r in run.results)


def test_ai_failure_falls_back_to_boundary_cases(setup):
    client, holder, _ = setup
    holder["config"] = AiConfig(model="fake", cache_dir=holder["config"].cache_dir, use_cache_only=True)
    res = client.post("/api/edgecase/run", json=body(command(FIXED), command(BUGGY), include_ai_cases=True))
    assert res.status_code == 200, res.text
    run = EdgecaseRun.model_validate(res.json())
    assert len(run.cases) == 30 and all(c.origin != "ai_suggested" for c in run.cases)


def test_ai_case_matching_a_boundary_case_runs_once(setup):
    client, holder, _ = setup
    first = client.post("/api/edgecase/run", json=body(command(FIXED), command(BUGGY), max_cases=3)).json()
    dup = first["cases"][0]["inputs"]
    holder["client"] = FakeClient(json.dumps({"cases": [{"rule": "dup", "inputs": dup}]}))
    res = client.post(
        "/api/edgecase/run", json=body(command(FIXED), command(BUGGY), include_ai_cases=True, max_cases=3)
    )
    run = EdgecaseRun.model_validate(res.json())
    keys = [tuple(sorted((k, str(v)) for k, v in c.inputs.items())) for c in run.cases]
    assert len(keys) == len(set(keys)) == 3


def test_run_over_budget_answers_504(setup, monkeypatch):
    client, _, _ = setup
    monkeypatch.setattr(routes_core, "RUN_BUDGET_S", -1)
    res = client.post("/api/edgecase/run", json=body(command(FIXED), command(BUGGY)))
    assert res.status_code == 504 and res.json()["code"] == "EDGECASE_TIMEOUT"


def test_symlink_under_samples_pointing_outside_is_refused(tmp_path, monkeypatch):
    (tmp_path / "samples").mkdir()
    (tmp_path / "secret.py").write_text("")
    (tmp_path / "samples" / "run.py").symlink_to(tmp_path / "secret.py")
    monkeypatch.setattr(guard, "REPO", tmp_path)
    assert not guard._in_samples("samples/run.py")


def test_custom_case_runs_single_manual_input(setup):
    client, _, space = setup
    inputs = {"balance": "27375.00", "rate": "7.25", "days_late": "0"}
    res = client.post(
        "/api/edgecase/custom",
        json={**body(command(FIXED), command(BUGGY)), "inputs": inputs},
    )
    assert res.status_code == 200, res.text
    run = EdgecaseRun.model_validate(res.json())
    assert run.summary.total == 1
    assert run.cases[0].origin == "manual"
    assert run.cases[0].id == "manual-1"
    space.register_program(None, {"LOANCALC.cbl": ""}, program_id="LOANCALC")
    assert space.context("LOANCALC", run_id=run.run_id).run == run


def test_case_trace_packs_input_and_runs_interpreter(setup):
    client, _, _ = setup
    savings_dir = ROOT / "samples" / "savings"
    savings_src = (savings_dir / "SAVINGS.cbl").read_text()
    savings_mapping = json.loads((savings_dir / "mapping.json").read_text())
    res = client.post(
        "/api/edgecase/case-trace",
        json={
            "source": {"main": "SAVINGS.cbl", "files": {"SAVINGS.cbl": savings_src}},
            "mapping": savings_mapping,
            "inputs": {
                "balance": "27375.00",
                "annual_rate": "7.25",
                "days_in_month": "30",
                "customer_type": "1",
            },
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["trace_id"].startswith("t-")
    assert data["trace"]["outcome"]["status"] == "completed"
    assert len(data["trace"]["events"]) > 0


def test_case_trace_preserves_high_bit_comp3_bytes(setup):
    client, _, _ = setup
    loan_dir = ROOT / "samples" / "loancalc"
    loan_src = (loan_dir / "LOANCALC.cbl").read_text()
    loan_mapping = json.loads((loan_dir / "mapping.json").read_text())
    res = client.post(
        "/api/edgecase/case-trace",
        json={
            "source": {"main": "LOANCALC.cbl", "files": {"LOANCALC.cbl": loan_src}},
            "mapping": loan_mapping,
            "inputs": {
                "balance": "9999999.99",
                "rate": "0.050",
                "days_late": "31",
            },
        },
    )
    assert res.status_code == 200, res.text
    trace = res.json()["trace"]
    assert trace["outcome"]["status"] == "completed", trace["outcome"]


GOOD_INPUTS = {"balance": "1000.00", "rate": "0.015", "days_late": "45"}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"balance": "abc"}, "balance must be a number, but got 'abc'"),
        ({"balance": ""}, "balance must be a number, but it is blank"),
        ({"balance": "NaN"}, "balance must be a number, but got 'NaN'"),
        ({"balance": "1e999999999"}, "balance must be a number, but got '1e999999999'"),
        ({"balance": None}, "balance is missing"),
    ],
)
def test_custom_case_rejects_unusable_input(setup, change, message):
    client, _, _ = setup
    payload = {**body(command(FIXED), command(BUGGY)), "inputs": {**GOOD_INPUTS, **change}}
    res = client.post("/api/edgecase/custom", json=payload)
    assert res.status_code == 422, res.text
    assert res.json()["code"] == "INVALID_CASE_INPUT"
    assert res.json()["message"] == message


@pytest.mark.parametrize("value", ["1000", "-5.25", "+10", ".5", " 7 "])
def test_custom_case_accepts_plain_decimals(setup, value):
    client, _, _ = setup
    payload = {**body(command(FIXED), command(BUGGY)), "inputs": {**GOOD_INPUTS, "balance": value}}
    res = client.post("/api/edgecase/custom", json=payload)
    assert res.status_code == 200, res.text
    assert res.json()["summary"]["errored"] == 0


def test_case_trace_refuses_step_limit_above_server_maximum(setup):
    client, _, _ = setup
    loan_dir = ROOT / "samples" / "loancalc"
    loan_src = (loan_dir / "LOANCALC.cbl").read_text()
    loan_mapping = json.loads((loan_dir / "mapping.json").read_text())
    res = client.post(
        "/api/edgecase/case-trace",
        json={
            "source": {"main": "LOANCALC.cbl", "files": {"LOANCALC.cbl": loan_src}},
            "mapping": loan_mapping,
            "inputs": GOOD_INPUTS,
            "step_limit": routes_core.MAX_RUN_STEPS + 1,
        },
    )
    assert res.status_code == 422, res.text
    assert res.json()["code"] == "STEP_LIMIT_TOO_HIGH"
