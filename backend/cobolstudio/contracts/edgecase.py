"""EDGECASE contracts: adapters, mappings, test cases, results, regression suites.

ADAPTER CONTRACT (any implementation, any language):
  - Invoked as a command. Receives ONE JSON object on stdin, writes ONE JSON object on stdout.
  - Keys are the `json_path` names from the Mapping (flat, e.g. "balance").
  - Numbers are JSON numbers written from the exact decimal text; parse outputs as Decimal.
  - Non-zero exit or invalid JSON = Execution.status "crash" / "invalid_output".
  COBOL programs are wrapped automatically: JSON -> fixed-width record -> program -> record -> JSON.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import CONTRACTS_VERSION, Strict
from .layout import RecordLayout

# ---------------------------------------------------------------- adapters & mapping


class CobolTarget(Strict):
    program: str = Field(description="Path to .cbl relative to project root")
    copybook_dirs: list[str] = []
    input_record: str = Field(description="01-level name read from stdin")
    output_record: str = Field(description="01-level name written to stdout")
    executor: Literal["gnucobol", "interpreter"] = "gnucobol"


class AdapterSpec(Strict):
    name: str = Field(description="Display name, e.g. 'LOANCALC (COBOL)' or 'loancalc.py'")
    kind: Literal["cobol", "command"]
    command: list[str] = Field(default=[], description="For kind=command, e.g. ['python', 'loancalc.py']")
    cwd: str | None = None
    timeout_ms: int = Field(default=5000, ge=1, le=60000)
    cobol: CobolTarget | None = None


class FieldMapping(Strict):
    cobol_path: str = Field(description="LayoutField.path, e.g. 'LOAN-REC.BALANCE'")
    json_path: str = Field(description="Key in adapter JSON, e.g. 'balance'")
    direction: Literal["in", "out"]
    json_type: Literal["number", "integer", "string", "boolean"] = "number"


class Mapping(Strict):
    mapping_version: str = CONTRACTS_VERSION
    input_layout: RecordLayout
    output_layout: RecordLayout
    fields: list[FieldMapping] = Field(min_length=1)


# ---------------------------------------------------------------- lint

LintSeverity = Literal["high", "medium", "low"]


class LintFinding(Strict):
    rule: str = Field(description="e.g. 'COMP3_TO_FLOAT', 'SIGN_DROPPED', 'LENGTH_MISMATCH'")
    severity: LintSeverity
    cobol_path: str
    json_path: str | None = None
    message: str


# ---------------------------------------------------------------- cases & results

CaseOrigin = Literal["boundary", "ai_suggested", "regression", "manual"]


class TestCase(Strict):
    id: str
    origin: CaseOrigin
    rule: str = Field(description="Generator rule, e.g. 'max', 'max+1', 'round-half', 'neg-zero'")
    description: str = ""
    target_field: str | None = Field(default=None, description="json_path the rule targets")
    inputs: dict[str, str | None] = Field(
        description="json_path -> exact text value (decimal or string). None = omitted."
    )


ExecStatus = Literal["ok", "crash", "timeout", "invalid_output"]


class Execution(Strict):
    implementation: str = Field(description="AdapterSpec.name")
    status: ExecStatus
    outputs: dict[str, str | None] | None = Field(default=None, description="json_path -> exact text value")
    stderr: str = ""
    duration_ms: int = Field(default=0, ge=0)
    trace_ref: str | None = Field(default=None, description="Trace id for COBOL runs (drill-down)")


DiscrepancyClass = Literal["ROUNDING", "TRUNCATION", "OVERFLOW", "SIGN", "PRECISION", "FORMAT", "CRASH"]


class Discrepancy(Strict):
    id: str
    case_id: str
    field: str = Field(description="json_path that differs")
    expected: str | None = Field(description="Reference (COBOL) value")
    actual: str | None = Field(description="Candidate value")
    klass: DiscrepancyClass = Field(alias="class")
    detail: str = ""


class CaseResult(Strict):
    case_id: str
    reference: Execution
    candidate: Execution
    verdict: Literal["match", "mismatch", "error"]
    discrepancies: list[Discrepancy] = []


class RunSummary(Strict):
    total: int = Field(ge=0)
    matched: int = Field(ge=0)
    mismatched: int = Field(ge=0)
    errored: int = Field(ge=0)
    by_class: dict[DiscrepancyClass, int] = {}


class EdgecaseRun(Strict):
    run_version: str = CONTRACTS_VERSION
    run_id: str
    created_at: str = Field(description="ISO-8601 UTC")
    reference: AdapterSpec
    candidate: AdapterSpec
    lint: list[LintFinding] = []
    cases: list[TestCase]
    results: list[CaseResult]
    summary: RunSummary


class RegressionSuite(Strict):
    suite_version: str = CONTRACTS_VERSION
    name: str
    mapping: Mapping
    cases: list[TestCase]
    expected: dict[str, dict[str, str | None]] = Field(
        default={}, description="case_id -> expected outputs (from the reference implementation)"
    )
