# Day-1 Contracts (`0.2.0`)

**Source of truth:** `backend/cobolstudio/contracts/*.py` (`CONTRACTS_VERSION = "0.2.0"`).  
**Changelog:** `0.2.0` (additive): `ai.BusinessRule.verified: bool = False`, set by the citation verifier so the UI can flag rules whose citations do not resolve.  
**Generated artifacts** (do not hand-edit; regenerate with `make contracts`):
- JSON Schema: `contracts/schema/cobolstudio.schema.json`
- Example fixtures: `contracts/examples/*.json`
- TypeScript types: `web/src/types/contracts.ts`

Every model inherits from `Strict` (`extra="forbid"`), so unknown fields fail loudly.

---

## 1. Core Data Rules

1. **No floats for COBOL values.** Numeric values are always `DecimalStr` (exact decimal text, e.g. `"-1234.50"`) parsed with `decimal.Decimal`.
2. **Raw bytes are lowercase hex.** `HexStr` (e.g. `"01234c"` for `COMP-3 +1234`).
3. **Every IR node & diagnostic carries `SrcLoc`** (`file`, `line`, `col`, `end_line?`) mapped back through `COPY` expansion.

---

## 2. Contract Modules

| Module | Key Models | Producer → Consumer |
|---|---|---|
| `common.py` | `SrcLoc`, `Pic`, `Usage`, `Diagnostic` | Shared across all modules |
| `ir.py` | `Program`, `DataItem`, `Condition88`, `Paragraph`, `BasicBlock`, `CompileResult` | `core` compiler → `core` interpreter, `ai`, `web` |
| `layout.py` | `RecordLayout`, `LayoutField` | `core` data-division pass → `edgecase`, `web` |
| `trace.py` | `Trace`, `TraceEvent`, `FieldChange`, `RunOutcome` | `core` interpreter (or GnuCOBOL fallback) → `web` Simulator/Visualiser, `edgecase`, `ai` |
| `edgecase.py` | `AdapterSpec`, `Mapping`, `LintFinding`, `TestCase`, `Execution`, `Discrepancy`, `CaseResult`, `EdgecaseRun`, `RegressionSuite` | `edgecase` → `web`, `ai` |
| `ai.py` | `Citation`, `Claim`, `ExplainRequest`, `Explanation`, `BusinessRule`, `RuleCatalogue` | `ai` → `web` |
| `api.py` | `SourceBundle`, `CompileRequest`, `RunRequest`, `RunResponse`, `LayoutRequest`, `LayoutResponse`, `EdgecaseRunRequest`, `RulesRequest`, `ApiError`, `Health` | `api` ↔ `web` |

---

## 3. HTTP API Surface (`/api`)

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/health` | — | `Health` |
| `POST /api/compile` | `CompileRequest` | `ir.CompileResult` |
| `POST /api/run` | `RunRequest` | `RunResponse` |
| `POST /api/layout` | `LayoutRequest` | `LayoutResponse` |
| `POST /api/edgecase/run` | `EdgecaseRunRequest` | `edgecase.EdgecaseRun` |
| `POST /api/ai/explain` | `ai.ExplainRequest` | `ai.Explanation` |
| `POST /api/ai/rules` | `RulesRequest` | `ai.RuleCatalogue` |

All `4xx`/`5xx` errors return `ApiError` (`code`, `message`, `diagnostics`), never raw stack traces.

---

## 4. EDGECASE Adapter Protocol

Any modern implementation (Python, Java, Node, etc.) is invoked as a command:
- **Input (stdin):** one JSON object whose keys are `FieldMapping.json_path` (flat, e.g. `{"balance": -123.45, "rate": 0.05}`).
- **Output (stdout):** one JSON object with the same `json_path` keys. Parse outputs as `Decimal` (`json.loads(..., parse_float=Decimal)`).
- **COBOL target:** wrapped automatically by `edgecase/adapters.py` (JSON ↔ fixed-width record using `RecordLayout` + `datamodel/`).

---

## 5. Diagnostic Codes

| Code | Meaning |
|---|---|
| `CS1xxx` | Preprocessor & lexer errors (fixed-format, missing `COPY` file, bad literal) |
| `CS2xxx` | Parser syntax errors |
| `CS3xxx` | Semantic & Data Division errors (undefined field, invalid `PIC`, `REDEFINES` mismatch, type error) |
| `CS4xxx` | Runtime / interpreter errors (`ON SIZE ERROR` unhandled, division by zero, step limit) |
| `CS9001` | Unsupported COBOL feature outside the MVP subset (`docs/plan.md` §3.1) |

---

## 6. Changing a Contract

1. Branch `contract/<task-id>-<desc>` with **contract changes only** and the `contract-change` label.
2. Prefer additive optional fields; breaking changes require Lead approval first.
3. Update `backend/cobolstudio/contracts/*.py`, bump `CONTRACTS_VERSION`, run `make contracts`, and update `contracts/examples/*.json` and this file.
