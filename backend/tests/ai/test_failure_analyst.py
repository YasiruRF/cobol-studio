"""I-03: Failure Analyst (explain discrepancy + propose edge cases) with a mocked model. No network."""

import json
import pathlib

import pytest

from cobolstudio.ai.cache import ResponseCache
from cobolstudio.ai.code_analyst import CacheMissError
from cobolstudio.ai.config import AiConfig
from cobolstudio.ai.failure_analyst import FailureAnalyst
from cobolstudio.ai.tools import GroundingContext, ToolError
from cobolstudio.contracts.edgecase import EdgecaseRun, FieldMapping, Mapping
from cobolstudio.contracts.ir import Program
from cobolstudio.contracts.layout import RecordLayout
from cobolstudio.contracts.trace import Trace

EXAMPLES = pathlib.Path(__file__).resolve().parents[3] / "contracts" / "examples"
CFG = AiConfig(model="fake-model")
NOW = "2026-12-03T10:00:00Z"


def _load(name, model):
    return model.model_validate(json.loads((EXAMPLES / f"{name}.json").read_text()))


class FakeClient:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []

    def generate(self, *, agent, instruction, prompt, tools):
        self.calls.append({"agent": agent, "instruction": instruction, "prompt": prompt, "tools": tools})
        return self.replies.pop(0)


@pytest.fixture
def ctx() -> GroundingContext:
    layout = _load("layout.record", RecordLayout)
    mapping = Mapping(
        input_layout=layout,
        output_layout=layout,
        fields=[
            FieldMapping(cobol_path="A.BALANCE", json_path="balance", direction="in"),
            FieldMapping(cobol_path="A.RATE", json_path="rate", direction="in"),
            FieldMapping(cobol_path="A.MONTHS", json_path="months", direction="in", json_type="integer"),
            FieldMapping(cobol_path="A.INTEREST", json_path="interest", direction="out"),
        ],
    )
    source = "\n".join(f"       LINE {n}" for n in range(1, 31))
    return GroundingContext(
        sources={"LOANCALC.cbl": source},
        program=_load("ir.program", Program),
        trace=_load("trace.run", Trace),
        run=_load("edgecase.run", EdgecaseRun),
        mapping=mapping,
    )


def explanation_reply(line: int = 18) -> str:
    claim = {
        "text": "COBOL rounds half away from zero.",
        "kind": "fact",
        "citations": [
            {"kind": "source", "src": {"file": "LOANCALC.cbl", "line": line}},
            {"kind": "discrepancy", "ref": "d-0001"},
        ],
    }
    return json.dumps(
        {
            "summary": "Banker's rounding on float.",
            "claims": [claim],
            "suggested_fix": "Use Decimal ROUND_HALF_UP.",
        }
    )


def test_explain_discrepancy_is_failure_analyst_with_fix_and_verified(ctx):
    client = FakeClient(explanation_reply())
    exp = FailureAnalyst(client, CFG, now=lambda: NOW).explain_discrepancy("d-0001", ctx, "LOANCALC")
    assert exp.agent == "failure_analyst" and exp.target_kind == "discrepancy"
    assert exp.suggested_fix == "Use Decimal ROUND_HALF_UP."
    assert exp.claims[0].verified is True
    call = client.calls[0]
    assert call["agent"] == "failure_analyst"
    assert "ROOT CAUSE" in call["instruction"]
    assert "d-0001" in call["prompt"] and "mapping_fields" in call["prompt"]


def test_explain_unverifiable_citation_stays_unverified(ctx):
    exp = FailureAnalyst(FakeClient(explanation_reply(line=500)), CFG, now=lambda: NOW).explain_discrepancy(
        "d-0001", ctx, "LOANCALC"
    )
    assert exp.claims[0].verified is False


def proposal(*cases: dict) -> str:
    return json.dumps({"cases": list(cases)})


def case(inputs: dict, rule: str = "tie", target: str | None = "balance") -> dict:
    return {"rule": rule, "description": "d", "target_field": target, "inputs": inputs}


def test_propose_cases_filters_invalid_and_duplicates(ctx):
    reply = proposal(
        case({"balance": "2000.005", "rate": "0.01"}),
        case({"balance": "1000.33", "rate": "0.015"}),  # duplicate of existing c-0007
        case({"nope": "1"}),  # unknown field
        case({"balance": "abc"}),  # not a decimal
        case({"months": "1.5"}),  # not an integer
        case({"balance": "NaN"}),  # not finite
        case({"balance": "1"}, target="interest"),  # target is not an input
        case({"balance": "-0.005", "months": "12"}, rule="neg-tie"),
        case({"balance": None}),
    )
    out = FailureAnalyst(FakeClient(reply), CFG).propose_cases(ctx)
    assert [c.id for c in out.cases] == ["ai-1", "ai-2", "ai-3"]
    assert [c.rule for c in out.cases] == ["tie", "neg-tie", "tie"]
    assert all(c.origin == "ai_suggested" for c in out.cases)
    assert out.rejected == 6


def test_propose_cases_rejects_oversized_values(ctx):
    huge = case({"balance": "1e999999999"}) | {"rule": "x" * 500}
    long_text = case({"rate": "1" * 65})
    out = FailureAnalyst(FakeClient(proposal(huge, long_text)), CFG).propose_cases(ctx)
    assert out.cases == [] and out.rejected == 2


@pytest.mark.parametrize("bad", ["1E+9", " 5 ", "1_000", "+5", "5.", ".5", "0x10", "1,5", "١٢٣", "9" * 31])
def test_propose_cases_requires_plain_decimal_text(ctx, bad):
    out = FailureAnalyst(FakeClient(proposal(case({"balance": bad}))), CFG).propose_cases(ctx)
    assert out.cases == [] and out.rejected == 1


@pytest.mark.parametrize("good", ["0", "-0", "12.50", "-0.005", "9" * 30])
def test_propose_cases_accepts_plain_decimal_text(ctx, good):
    out = FailureAnalyst(FakeClient(proposal(case({"balance": good}))), CFG).propose_cases(ctx)
    assert len(out.cases) == 1


def test_propose_cases_respects_max_and_rejects_numeric_json(ctx):
    many = proposal(*[case({"balance": f"{n}.005"}) for n in range(1, 8)])
    out = FailureAnalyst(FakeClient(many), CFG).propose_cases(ctx, max_cases=3)
    assert len(out.cases) == 3 and out.rejected == 4

    numeric = '{"cases": [{"rule": "x", "inputs": {"balance": 1.005}}]}'
    client = FakeClient(numeric, proposal(case({"balance": "1.005"})))
    out = FailureAnalyst(client, CFG).propose_cases(ctx)
    assert len(client.calls) == 2 and out.cases[0].inputs == {"balance": "1.005"}


def test_propose_cases_needs_mapping_and_uses_cache(ctx, tmp_path):
    with pytest.raises(ToolError):
        FailureAnalyst(FakeClient(), CFG).propose_cases(GroundingContext())

    cache = ResponseCache(tmp_path)
    first = FailureAnalyst(FakeClient(proposal(case({"balance": "5.005"}))), CFG, cache)
    a = first.propose_cases(ctx)
    second_client = FakeClient()
    b = FailureAnalyst(second_client, CFG, cache).propose_cases(ctx)
    assert a.cases == b.cases and second_client.calls == []
    offline = AiConfig(model="fake-model", use_cache_only=True)
    with pytest.raises(CacheMissError):
        FailureAnalyst(FakeClient(), offline).propose_cases(ctx)


def _rerun(ctx: GroundingContext, actual: str) -> GroundingContext:
    """A new EDGECASE run: fresh run_id, same discrepancy ids (d-0001...), different candidate values."""
    results = [
        r.model_copy(
            update={"discrepancies": [d.model_copy(update={"actual": actual}) for d in r.discrepancies]}
        )
        for r in ctx.run.results
    ]
    run = ctx.run.model_copy(update={"run_id": f"r-{actual}", "results": results})
    return GroundingContext(
        sources=ctx.sources, program=ctx.program, trace=ctx.trace, run=run, mapping=ctx.mapping
    )


def test_explain_discrepancy_is_not_served_stale_across_runs(ctx, tmp_path):
    """#38: d-0001 of a re-run is a new question, even with the same COBOL source."""
    cache = ResponseCache(tmp_path)
    client = FakeClient(explanation_reply(), explanation_reply())
    analyst = FailureAnalyst(client, CFG, cache, now=lambda: NOW)
    analyst.explain_discrepancy("d-0001", ctx, "LOANCALC")
    analyst.explain_discrepancy("d-0001", ctx, "LOANCALC")
    assert len(client.calls) == 1  # same run: cache hit
    analyst.explain_discrepancy("d-0001", _rerun(ctx, "999.99"), "LOANCALC")
    assert len(client.calls) == 2


def test_identical_rerun_with_new_ids_is_a_cache_hit(ctx, tmp_path):
    """I-06: run_id / trace_id are fresh per request; a recorded demo answer must still be found."""
    cache = ResponseCache(tmp_path)
    client = FakeClient(explanation_reply())
    analyst = FailureAnalyst(client, CFG, cache, now=lambda: NOW)
    analyst.explain_discrepancy("d-0001", ctx, "LOANCALC")
    same = GroundingContext(
        sources=ctx.sources,
        program=ctx.program,
        trace=ctx.trace,
        run=ctx.run.model_copy(update={"run_id": "r-0-fresh"}),
        mapping=ctx.mapping,
    )
    analyst.explain_discrepancy("d-0001", same, "LOANCALC")
    assert len(client.calls) == 1


def test_different_trace_is_a_cache_miss(ctx, tmp_path):
    cache = ResponseCache(tmp_path)
    client = FakeClient(explanation_reply(), explanation_reply())
    analyst = FailureAnalyst(client, CFG, cache, now=lambda: NOW)
    analyst.explain_discrepancy("d-0001", ctx, "LOANCALC")
    outcome = ctx.trace.outcome.model_copy(update={"stdout": "something else"})
    other = GroundingContext(
        sources=ctx.sources,
        program=ctx.program,
        trace=ctx.trace.model_copy(update={"outcome": outcome}),
        run=ctx.run,
        mapping=ctx.mapping,
    )
    analyst.explain_discrepancy("d-0001", other, "LOANCALC")
    assert len(client.calls) == 2


def test_explain_discrepancy_passes_the_run_id(ctx):
    seen = []

    class Spy(FailureAnalyst):
        def explain(self, req, c):
            seen.append(req)
            return super().explain(req, c)

    Spy(FakeClient(explanation_reply()), CFG, now=lambda: NOW).explain_discrepancy("d-0001", ctx, "LOANCALC")
    assert seen[0].run_id == ctx.run.run_id


def test_propose_cases_cache_key_follows_discrepancies_and_types(ctx, tmp_path):
    """#38: new discrepancies, or a field whose type changed, must not reuse old proposals."""
    cache = ResponseCache(tmp_path)
    one = proposal(case({"balance": "5.005"}))
    client = FakeClient(one, one, one)
    FailureAnalyst(client, CFG, cache).propose_cases(ctx)
    FailureAnalyst(client, CFG, cache).propose_cases(_rerun(ctx, "999.99"))
    assert len(client.calls) == 2
    fields = [
        f.model_copy(update={"json_type": "string"}) if f.json_path == "rate" else f
        for f in ctx.mapping.fields
    ]
    ctx.mapping = ctx.mapping.model_copy(update={"fields": fields})
    FailureAnalyst(client, CFG, cache).propose_cases(ctx)
    assert len(client.calls) == 3


def test_discrepancy_values_reach_the_prompt_wrapped(ctx):
    """#39: discrepancy values are runtime data, so they sit inside the untrusted delimiters."""
    from cobolstudio.ai.tools import UNTRUSTED_NOTICE

    client = FakeClient(proposal(case({"balance": "5.005"})))
    FailureAnalyst(client, CFG).propose_cases(ctx)
    prompt = client.calls[0]["prompt"]
    assert prompt.split("## Discrepancies found so far\n", 1)[1].startswith(UNTRUSTED_NOTICE)
    assert prompt.split("## Input fields (json_path: type)\n", 1)[1].startswith(UNTRUSTED_NOTICE)


def test_boolean_inputs_must_be_true_or_false():
    from cobolstudio.ai.failure_analyst import _inputs_valid

    types = {"is_overdue": "boolean"}
    assert _inputs_valid({"is_overdue": "true"}, types)
    assert _inputs_valid({"is_overdue": "false"}, types)
    assert not _inputs_valid({"is_overdue": "maybe"}, types)
