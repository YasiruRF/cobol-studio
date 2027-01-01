# Day-1 Contracts (`0.7.0`)

**Source of truth:** `backend/cobolstudio/contracts/*.py` (`CONTRACTS_VERSION = "0.7.0"`).  
**Changelog:** `0.7.0` (additive): `api.CaseTraceRequest` (`POST /api/edgecase/case-trace`) and `api.CustomEdgecaseRequest` (`POST /api/edgecase/custom`). `0.6.0` (additive): `ir.UnstringOp` (`UNSTRING ... DELIMITED BY ... INTO ...`). `0.5.0` (additive): `ir.StringOp` (`STRING ... DELIMITED BY ... INTO ...`) and `ir.InspectOp` (`INSPECT ... TALLYING / REPLACING`). `0.4.0` (additive): `common.PicCategory` adds `"NUMERIC-EDITED"` for formatted display pictures (`Z`, `.`, `,`, `-`, `+`, `$`, `0`). `0.3.0` (additive): `ir.StrLit.all: bool = False` for `ALL "literal"` (repeat to fill the receiver, #45). `0.2.0` (additive): `ai.BusinessRule.verified: bool = False`, set by the citation verifier so the UI can flag rules whose citations do not resolve.  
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
| `POST /api/edgecase/case-trace` | `CaseTraceRequest` | `RunResponse` |
| `POST /api/edgecase/custom` | `CustomEdgecaseRequest` | `edgecase.EdgecaseRun` |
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

Codes in use (messages follow GnuCOBOL 3.1.2 wording):

| Code | Meaning |
|---|---|
| `CS1001` | Copybook not found / circular `COPY` |
| `CS1002` | Unterminated literal |
| `CS1003` | Invalid character |
| `CS1004` | Continuation line with no preceding line (warning) |
| `CS2001` | Syntax error |
| `CS2002` | Inline `PERFORM` not terminated by `END-PERFORM` |
| `CS3001` | Invalid `PICTURE` |
| `CS3002` | Level-number structure |
| `CS3003` | `PICTURE` / `USAGE` clause (missing, on a group, incompatible) |
| `CS3004` | `REDEFINES` (not the original, not adjacent, larger, undefined) |
| `CS3010` | Name or paragraph not defined |
| `CS3011` | Name or paragraph ambiguous (needs qualification) |
| `CS3012` | Wrong number of subscripts |
| `CS3013` | Subscript / reference modification out of bounds |
| `CS3014` | Condition-name (88) misuse |
| `CS3015` | Not numeric / not an integer where one is required |
| `CS3016` | Invalid `MOVE` |
| `CS3017` | `VALUE` clause (size and type mismatches are warnings) |

---

## 5a. IR Semantics (not visible in the schema)

- **`Compute.verb`:** `"COMPUTE"` means *each target = expr*. `ADD` / `SUBTRACT` / `MULTIPLY` / `DIVIDE` mean *each target = target OP expr* (`ADD A B TO C D` → verb `ADD`, expr `A + B`, targets `C`, `D`). GIVING forms are lowered to verb `COMPUTE` with the whole expression. The exception is `DIVIDE … REMAINDER`: verb `DIVIDE`, `remainder` set, expr = `dividend / divisor`, targets = quotient; remainder = dividend − quotient × divisor.
- **`PERFORM n TIMES`** uses a hidden 77-level field `$TIMES-k` (`PIC S9(9) COMP`, ids `t1`, `t2`…) appended after program storage. Names starting with `$` are compiler-generated.
- **Paragraph names:** `$ENTRY` holds statements before the first paragraph; statements right after a `SECTION` header form a paragraph named after the section; a name used in several sections becomes `P1 OF A-SEC`.
- **`storage_size`** covers all items, LINKAGE included (zero-filled; there is no `CALL`).
- **`STOP RUN`** ends the run even inside a performed paragraph (GnuCOBOL).

---

## 6. Changing a Contract

1. Branch `contract/<task-id>-<desc>` with **contract changes only** and the `contract-change` label.
2. Prefer additive optional fields; breaking changes require Lead approval first.
3. Update `backend/cobolstudio/contracts/*.py`, bump `CONTRACTS_VERSION`, run `make contracts`, and update `contracts/examples/*.json` and this file.
