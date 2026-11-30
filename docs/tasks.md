# COBOL Studio — Task Division & Verification Guide

**Submission deadline:** Thu 10 Dec 2026, 11:59 PM (target submit: 6:00 PM).  
**Branch rule:** Every task below gets its own branch `<type>/<task-id>-<short-desc>` (lowercase, e.g. `feat/c-01-preprocessor`) and PR to `main`. See [AGENTS.md](../AGENTS.md).

---

## 1. Team Ownership & Parallel Tracks

| Role | Owns | Task Prefixes | Day-1 Decoupling |
|---|---|---|---|
| **Lead** | Preprocessor, Compiler, IR, Interpreter, Conformance, Final Integration | `C-01`..`C-08` | Publishes IR & Trace via contracts |
| **Member 2** | `core/datamodel/`, EDGECASE engine, Demo programs (`LOANCALC`) | `D-01`..`D-02`, `E-01`..`E-06` | Runs EDGECASE on GnuCOBOL from Day 1 (never blocked on interpreter) |
| **Member 3** | Next.js Studio UI (Editor, Simulator, Visualiser, EDGECASE UI) | `W-01`..`W-06` | Builds against `web/src/lib/fixtures.ts` until API routes land |
| **Member 4** | Gemini + ADK AI Layer, FastAPI routes, Sandbox, `AI_TOOLS.md`, Video | `I-01`..`I-07` | Unit tests mock Gemini; caches real responses in `cache.py` |

### Milestones (`docs/plan.md` §8)
- **Tue 1 Dec:** Contracts frozen, repo bootstrapped, `LOANCALC.cbl` + `loancalc.py` written (`E-01`).
- **Fri 4 Dec (Checkpoint 1):** EDGECASE detects the rounding bug end-to-end via CLI (`E-01`..`E-05`); compiler emits IR for `LOANCALC` (`C-01`..`C-06`).
- **Sat 5 Dec:** Team registration locks. Interpreter runs `LOANCALC` matching GnuCOBOL (`C-07`, `C-08`).
- **Mon 7 Dec (Checkpoint 2):** Full 3-minute demo script works locally end-to-end (`W-02`..`W-06`, `I-01`..`I-05`).
- **Tue 8 Dec:** Feature freeze. Bug fixes, ≥15 conformance tests, polish.
- **Wed 9 – Thu 10 Dec:** Record video, finalize submission template & `AI_TOOLS.md`, submit by 6 PM (`I-06`, `I-07`).

---

## 2. Lead — Core Compiler, IR & Interpreter (`backend/cobolstudio/core/`)

### `C-01`: Fixed-format Preprocessor & `COPY` Expansion
- **Branch:** `feat/c-01-preprocessor` · **Depends on:** None
- **Scope:** `backend/cobolstudio/core/preprocess.py`, `backend/tests/core/test_preprocess.py`
- **Expected Outcome:** Handles COBOL fixed format (cols 1–6 sequence area, col 7 indicator `*`/`/`/`-`, cols 8–72 code), expands `COPY <name>` from copybook files in `SourceBundle`, and emits a `SrcLoc` source map for every output line. Missing copybooks emit `Diagnostic(code="CS1001", severity="error")`.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_preprocess.py -q`
  - Verify comments, continuations, nested/missing `COPY`, and exact `SrcLoc(file, line, col)` mapping back to copybook lines.

### `C-02`: Lexer
- **Branch:** `feat/c-02-lexer` · **Depends on:** `C-01`
- **Scope:** `backend/cobolstudio/core/lexer.py`, `backend/tests/core/test_lexer.py`
- **Expected Outcome:** Tokenises preprocessed COBOL (keywords, identifiers, numeric/string/figurative literals, level numbers, `PIC` strings, operators, period `.`) with `SrcLoc` on every token. Invalid tokens emit `CS1xxx` diagnostics.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_lexer.py -q`
  - Tokenise `samples/hello/HELLO.cbl` and `LOANCALC.cbl`; assert token types, values, and `SrcLoc`.

### `C-03`: PIC Parser & Data Division Layout
- **Branch:** `feat/c-03-pic-parser` · **Depends on:** `C-02`
- **Scope:** `backend/cobolstudio/core/pic.py`, `backend/cobolstudio/core/layout.py`, `backend/tests/core/test_layout.py`
- **Expected Outcome:** Parses `PIC 9 X A S V P` (including repeat counts like `S9(7)V99`), `USAGE DISPLAY | COMP | COMP-3`, `OCCURS`, `REDEFINES`, `VALUE`, and level-number hierarchy (`01`–`49`, `77`, `88`). Computes byte offsets/lengths into `contracts.ir.DataItem` and `contracts.layout.RecordLayout`.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_layout.py -q`
  - Compare computed byte lengths & offsets against GnuCOBOL (`FUNCTION LENGTH` / `cobc` output) for `DISPLAY`, `COMP`, `COMP-3`, group items, and `REDEFINES`.

### `C-04`: Recursive-Descent Parser (AST)
- **Branch:** `feat/c-04-parser` · **Depends on:** `C-02`
- **Scope:** `backend/cobolstudio/core/ast.py`, `backend/cobolstudio/core/parser.py`, `backend/tests/core/test_parser.py`
- **Expected Outcome:** Hand-written recursive-descent parser for the MVP subset (`docs/plan.md` §3.1): `IDENTIFICATION`, `ENVIRONMENT`, `DATA` (`WORKING-STORAGE`, `LINKAGE`), `PROCEDURE` (`MOVE`, `COMPUTE`, `ADD`/`SUBTRACT`/`MULTIPLY`/`DIVIDE` with `GIVING`/`ROUNDED`/`ON SIZE ERROR`, `IF/ELSE`, `EVALUATE`, `PERFORM` paragraph/`THRU`/`TIMES`/`UNTIL`/`VARYING`, `DISPLAY`, `ACCEPT`, `SET`, `INITIALIZE`, `STOP RUN`, `GOBACK`). Unsupported constructs emit `Diagnostic(code="CS9001")` without crashing.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_parser.py -q`
  - Parse `HELLO.cbl`, `LOANCALC.cbl`, and syntax-error / unsupported-feature fixtures; assert AST structure and `CS2xxx` / `CS9001` diagnostics.

### `C-05`: Semantic Analysis
- **Branch:** `feat/c-05-semantic` · **Depends on:** `C-03`, `C-04`
- **Scope:** `backend/cobolstudio/core/semantic.py`, `backend/tests/core/test_semantic.py`
- **Expected Outcome:** Resolves symbol table, qualified names (`X OF Y`), `88` condition names, paragraph targets, and type/compatibility checks. Emits `CS3xxx` diagnostics with `SrcLoc` and helpful `hint` text.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_semantic.py -q`
  - Test undefined variable, ambiguous qualification, invalid `MOVE` target, missing paragraph, and verify `Diagnostic` codes + `hint`.

### `C-06`: IR Lowering (`COBOL-IR`)
- **Branch:** `feat/c-06-ir-lower` · **Depends on:** `C-05`
- **Scope:** `backend/cobolstudio/core/lower.py`, `backend/cobolstudio/__init__.py` (or `compiler.py`), `backend/tests/core/test_lower.py`
- **Expected Outcome:** Lowers validated AST into `contracts.ir.CompileResult` (`Program` → `Paragraph` → `BasicBlock` → `Instr` + terminator). Loops (`PERFORM UNTIL/TIMES/VARYING`) are lowered into basic blocks + `Branch`. Every instruction carries `SrcLoc`.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_lower.py -q`
  - Compile `LOANCALC.cbl` and validate the output JSON against `contracts.ir.CompileResult.model_validate(...)`.

### `C-07`: IR Interpreter & Trace Emitter
- **Branch:** `feat/c-07-interpreter` · **Depends on:** `C-06`, `D-01`, `D-02`
- **Scope:** `backend/cobolstudio/core/interpreter.py`, `backend/tests/core/test_interpreter.py`
- **Expected Outcome:** Executes `contracts.ir.Program` against a `bytearray` buffer using `core/datamodel/`. Maintains a `PERFORM` call stack, enforces `step_limit`, handles `ROUNDED` and `ON SIZE ERROR`, and emits `contracts.trace.Trace` with per-step `FieldChange` (`before_bytes`, `after_bytes`, `before_val`, `after_val`).
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_interpreter.py -q`
  - Run `LOANCALC.cbl` and verify `Trace` validates against `contracts.trace.Trace`, `step_limit` stops infinite loops cleanly, and `COMP-3` byte changes appear in `FieldChange`.

### `C-08`: GnuCOBOL Conformance Suite (≥ 15 Programs)
- **Branch:** `test/c-08-conformance` · **Depends on:** `C-07`
- **Scope:** `samples/conformance/*.cbl`, `backend/tests/core/test_conformance.py`
- **Expected Outcome:** At least 15 small COBOL programs covering arithmetic, `ROUNDED`, `ON SIZE ERROR`, high-order truncation, `COMP-3`, `REDEFINES`, `OCCURS`, `IF`/`EVALUATE`, `PERFORM` variants, and `LOANCALC.cbl`. Every program's interpreter `stdout` matches GnuCOBOL (`cobolstudio/gnucobol`) `stdout` identically.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_conformance.py -q`
  - All ≥15 programs pass with exact `stdout` parity against recorded GnuCOBOL golden outputs (and live Docker check when Docker is available).

---

## 3. Member 2 — Data Model, EDGECASE & Demo Programs

### `D-01`: Byte Codec (`DISPLAY`, `COMP`, `COMP-3`)
- **Branch:** `feat/d-01-byte-codec` · **Depends on:** None
- **Scope:** `backend/cobolstudio/core/datamodel/codec.py`, `backend/tests/core/test_codec.py`
- **Expected Outcome:** Implements `encode(value: Decimal | str, field) -> bytes` and `decode(raw: bytes, field) -> Decimal | str` for `DISPLAY` (zoned, trailing sign overpunch), `COMP` (big-endian binary), and `COMP-3` (packed BCD with `C`/`D`/`F` sign nibbles), plus alphanumeric `PIC X`/`A`. Never uses `float`.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_codec.py -q`
  - Verify encoded hex bytes and decoded `Decimal` values against GnuCOBOL test programs for positive, negative, zero, and implied-decimal values.

### `D-02`: COBOL `MOVE` & Arithmetic Store Semantics
- **Branch:** `feat/d-02-store-semantics` · **Depends on:** `D-01`
- **Scope:** `backend/cobolstudio/core/datamodel/store.py`, `backend/tests/core/test_store.py`
- **Expected Outcome:** Implements `store(target, value, rounded: bool) -> (bytes, size_error: bool)` with COBOL high-order truncation, `ROUNDED` (half away from zero), unsigned sign-stripping, and alphanumeric left-justified space padding / right truncation.
- **How to Test:**
  - `cd backend && uv run pytest tests/core/test_store.py -q`
  - Every edge case (`.005` rounding, negative `.005`, overflow with/without `ROUNDED`, unsigned receiving negative) verified against GnuCOBOL.

### `E-01`: Demo Scenario Programs (`LOANCALC.cbl`, `loancalc.py`, `loancalc_fixed.py`)
- **Branch:** `feat/e-01-loancalc-demo` · **Depends on:** None
- **Scope:** `samples/loancalc/LOANCALC.cbl`, `samples/loancalc/loancalc.py`, `samples/loancalc/loancalc_fixed.py`, `samples/loancalc/mapping.json`
- **Expected Outcome:**
  - `LOANCALC.cbl`: computes monthly interest + late fees on `PIC S9(7)V99 COMP-3` balances using `COMPUTE ... ROUNDED`, including a silent high-order truncation case.
  - `loancalc.py`: intentionally buggy modern port (`float`, Python `round()` banker's rounding, no truncation, sign lost on negative balances) implementing the stdin/stdout JSON adapter contract.
  - `loancalc_fixed.py`: corrected `Decimal` port that passes all cases.
- **How to Test:**
  - Run `LOANCALC.cbl` in `cobolstudio/gnucobol` Docker image and pipe sample JSON into `loancalc.py` and `loancalc_fixed.py`.

### `E-02`: Static Compatibility Lint
- **Branch:** `feat/e-02-edgecase-lint` · **Depends on:** None
- **Scope:** `backend/cobolstudio/edgecase/lint.py`, `backend/tests/edgecase/test_lint.py`
- **Expected Outcome:** Analyses `(RecordLayout, Mapping)` and returns `list[contracts.edgecase.LintFinding]` flagging risky mappings (`COMP-3` → `float`, `S9(7)V99` → `int`, `PIC X` length mismatch, signed → unsigned, implied decimals).
- **How to Test:**
  - `cd backend && uv run pytest tests/edgecase/test_lint.py -q`
  - Lint `samples/loancalc/mapping.json` and assert `high` severity finding for `COMP-3` → `float`.

### `E-03`: Deterministic Boundary Case Generator
- **Branch:** `feat/e-03-edgecase-generator` · **Depends on:** None
- **Scope:** `backend/cobolstudio/edgecase/generator.py`, `backend/tests/edgecase/test_generator.py`
- **Expected Outcome:** Deterministically generates `list[contracts.edgecase.TestCase]` from `(RecordLayout, Mapping, seed)` up to `max_cases`: zero, ±smallest unit, ±max, max+1 (overflow), `.xx5` rounding boundaries, negative zero, all-9s, max-length/over-length strings.
- **How to Test:**
  - `cd backend && uv run pytest tests/edgecase/test_generator.py -q`
  - Assert same `(layout, mapping, seed)` produces identical `TestCase` list; verify `.xx5` and overflow cases are generated for `PIC S9(7)V99`.

### `E-04`: Adapter Harness (Command + GnuCOBOL Wrapper)
- **Branch:** `feat/e-04-adapters` · **Depends on:** `D-01`, `E-01`
- **Scope:** `backend/cobolstudio/edgecase/adapters.py`, `backend/tests/edgecase/test_adapters.py`
- **Expected Outcome:** Runs command adapters (`subprocess.run([...], timeout=..., input=...)`, never `shell=True`) and wraps COBOL targets (JSON ↔ fixed-width record via `RecordLayout` + `datamodel/`) inside `cobolstudio/gnucobol` with `--network none`, CPU/memory/timeout limits, or via the internal interpreter.
- **How to Test:**
  - `cd backend && uv run pytest tests/edgecase/test_adapters.py -q`
  - Execute a `TestCase` against `loancalc.py` and `LOANCALC.cbl` (GnuCOBOL) and get valid `contracts.edgecase.Execution` results.

### `E-05`: Differential Runner & Discrepancy Comparator
- **Branch:** `feat/e-05-diff-runner` · **Depends on:** `E-02`, `E-03`, `E-04`
- **Scope:** `backend/cobolstudio/edgecase/compare.py`, `backend/cobolstudio/edgecase/runner.py`, `backend/tests/edgecase/test_runner.py`
- **Expected Outcome:** Runs all cases through reference (COBOL) and candidate (modern), compares outputs with `Decimal`, classifies discrepancies (`ROUNDING | TRUNCATION | OVERFLOW | SIGN | PRECISION | FORMAT | CRASH`) with human-readable `Discrepancy.detail`, and returns `contracts.edgecase.EdgecaseRun`.
- **How to Test:**
  - `cd backend && uv run pytest tests/edgecase/test_runner.py -q`
  - **Checkpoint 1 check:** Running against `LOANCALC.cbl` vs `loancalc.py` detects ≥ 3 distinct discrepancy classes (`ROUNDING`, `TRUNCATION`, `SIGN`); running against `loancalc_fixed.py` produces `0` discrepancies.

### `E-06`: Regression Suite Save & Re-run
- **Branch:** `feat/e-06-regression` · **Depends on:** `E-05`
- **Scope:** `backend/cobolstudio/edgecase/regression.py`, `backend/tests/edgecase/test_regression.py`
- **Expected Outcome:** Saves any `TestCase` / discrepancy into a `contracts.edgecase.RegressionSuite` JSON file and replays it in one call.
- **How to Test:**
  - `cd backend && uv run pytest tests/edgecase/test_regression.py -q`
  - Save discrepancies from `loancalc.py`, replay against `loancalc.py` (fails) and `loancalc_fixed.py` (passes).

---

## 4. Member 3 — Studio UI (`web/`)

### `W-01`: Studio Layout, Navigation & Sample Loader
- **Branch:** `feat/w-01-studio-shell` · **Depends on:** None
- **Scope:** `web/src/app/page.tsx`, `web/src/components/`, `web/src/lib/api.ts`
- **Expected Outcome:** Clean 4-panel workspace shell with sample selector (`HELLO.cbl`, `LOANCALC.cbl`), Compile / Run / EDGECASE action bar, and health indicator (`GET /api/health`).
- **How to Test:**
  - `make web-check` passes; `make dev-web` renders all 4 panels without console errors.

### `W-02`: Monaco COBOL Editor & Diagnostics Panel
- **Branch:** `feat/w-02-monaco-editor` · **Depends on:** `W-01`
- **Scope:** `web/src/components/EditorPanel.tsx`, `web/src/components/DiagnosticsPanel.tsx`
- **Expected Outcome:** Monaco editor with COBOL syntax highlighting, error/warning squiggles from `CompileResult.diagnostics`, line highlighting synced to the Simulator's current step, and an "Explain error with Gemini" button on diagnostics.
- **How to Test:**
  - `make web-check` passes; clicking a diagnostic jumps to `SrcLoc.line:col` and triggers `/api/ai/explain` (or fixture fallback).

### `W-03`: Simulator Panel (Step, Rewind, COMP-3 Byte Inspector)
- **Branch:** `feat/w-03-simulator` · **Depends on:** `W-01`
- **Scope:** `web/src/components/SimulatorPanel.tsx`, `web/src/components/ByteInspector.tsx`
- **Expected Outcome:** Controls for Run / Step / Step-over / Rewind (indexing `Trace.events`), `PERFORM` call-stack view, and Variable Inspector showing decoded decimal value alongside raw hex bytes (`before_bytes` → `after_bytes`), highlighting `COMP-3` nibbles.
- **How to Test:**
  - `make web-check` passes; stepping and rewinding through `contracts/examples/trace.run.json` updates highlighted editor line, call stack, and hex bytes.

### `W-04`: Visualiser Panel (CFG, Data Flow & Business-Rule Catalogue)
- **Branch:** `feat/w-04-visualiser` · **Depends on:** `W-01`
- **Scope:** `web/src/components/VisualiserPanel.tsx`, `web/src/components/RuleCatalogue.tsx`
- **Expected Outcome:** React Flow (`@xyflow/react`) paragraph & basic-block CFG with executed trace path overlaid, field read/write data-flow view, and Business-Rule Catalogue where humans can mark Gemini-proposed rules `accepted` / `edited` / `rejected` and export Markdown. Visually separates deterministic facts from AI interpretations.
- **How to Test:**
  - `make web-check` passes; renders `contracts/examples/ir.program.json` CFG, overlays `trace.run.json` path, and exports a Markdown rule catalogue.

### `W-05`: EDGECASE Panel (Lint, Differential Results & Regression)
- **Branch:** `feat/w-05-edgecase-ui` · **Depends on:** `W-01`
- **Scope:** `web/src/components/EdgecasePanel.tsx`
- **Expected Outcome:** Displays `LintFinding`s, summary counts (`matched` / `mismatched` / `errors`), filterable discrepancy table by class (`ROUNDING`, `TRUNCATION`, `SIGN`, etc.), one-click "Save as Regression Test" and "Re-run Suite".
- **How to Test:**
  - `make web-check` passes; renders `contracts/examples/edgecase.run.json` showing lint findings and discrepancy classes.

### `W-06`: AI Explanation & Failure Investigation Drill-down
- **Branch:** `feat/w-06-ai-drilldown` · **Depends on:** `W-03`, `W-05`
- **Scope:** `web/src/components/ExplanationCard.tsx`
- **Expected Outcome:** Clicking a discrepancy opens the COBOL trace at that failing case in the Simulator and displays `Explanation` with explicit `fact` / `interpretation` labels, clickable `file:line` / `trace step` citations, and an `unverified` badge whenever `Claim.verified === false`.
- **How to Test:**
  - `make web-check` passes; renders `contracts/examples/ai.explanation.json` with clickable citations and `unverified` badge on unverified claims.

---

## 5. Member 4 — AI Layer, FastAPI, Sandbox & Submission

### `I-01`: Gemini + ADK Config, Grounding Tools & Citation Verifier
- **Branch:** `feat/i-01-ai-grounding` · **Depends on:** None
- **Scope:** `backend/cobolstudio/ai/config.py`, `tools.py`, `verify.py`, `cache.py`, `backend/tests/ai/test_verify.py`
- **Expected Outcome:**
  - ADK read-only grounding tools: `get_ir`, `get_source`, `get_trace`, `get_dataflow`, `get_discrepancy`, `get_trace_at`, `get_mapping`.
  - `verify.py`: verifies every `Citation` against actual source lines / trace steps / IDs and sets `Claim.verified = True | False`.
  - Untrusted COBOL source/comments wrapped in delimiters (prompt-injection safe).
  - `cache.py`: deterministic response cache for demo fallback.
- **How to Test:**
  - `cd backend && uv run pytest tests/ai/test_verify.py -q` (no network calls); verify invalid line/step citations are marked `verified=False`.

### `I-02`: Code Analyst & Business-Rule Catalogue Agents
- **Branch:** `feat/i-02-code-analyst` · **Depends on:** `I-01`
- **Scope:** `backend/cobolstudio/ai/code_analyst.py`, `rules.py`, `backend/tests/ai/test_code_analyst.py`
- **Expected Outcome:** ADK Code Analyst producing `contracts.ai.Explanation` (for paragraphs, fields, compiler diagnostics) and `contracts.ai.RuleCatalogue` (`BusinessRule` proposals per paragraph). Validates structured JSON with Pydantic, retries once on invalid output, and runs `verify.py`.
- **How to Test:**
  - `cd backend && uv run pytest tests/ai/test_code_analyst.py -q` (mocked Gemini model); assert valid `Explanation` and `RuleCatalogue` with `fact`/`interpretation` labels.

### `I-03`: Failure Analyst & Semantic Edge-Case Proposer
- **Branch:** `feat/i-03-failure-analyst` · **Depends on:** `I-01`
- **Scope:** `backend/cobolstudio/ai/failure_analyst.py`, `backend/tests/ai/test_failure_analyst.py`
- **Expected Outcome:** ADK Failure Analyst explaining `Discrepancy` root causes + suggested modern-code fix (`contracts.ai.Explanation`) and proposing semantic edge cases (`TestCase(origin="ai_suggested")`) that are executed deterministically by EDGECASE.
- **How to Test:**
  - `cd backend && uv run pytest tests/ai/test_failure_analyst.py -q` (mocked Gemini model); assert structured `Explanation` and `TestCase` list.

### `I-04`: FastAPI Routes (`/api/*`)
- **Branch:** `feat/i-04-api-routes` · **Depends on:** `C-06`, `C-07`, `E-05`, `I-02`, `I-03`
- **Scope:** `backend/cobolstudio/api/app.py`, `backend/cobolstudio/api/routes_*.py`, `backend/tests/api/test_api.py`
- **Expected Outcome:** Thin FastAPI routes matching `contracts/api.py`: `POST /api/compile`, `POST /api/run`, `POST /api/layout`, `POST /api/edgecase/run`, `POST /api/ai/explain`, `POST /api/ai/rules`, plus `GET /api/health`. Enforces 1 MB body limit, `step_limit`, `max_cases`, and returns `ApiError` on failures.
- **How to Test:**
  - `cd backend && uv run pytest tests/api/test_api.py -q` using `TestClient`; verify all 7 endpoints return contract-valid JSON.

### `I-05`: Containerised Sandbox Hardening
- **Branch:** `feat/i-05-sandbox` · **Depends on:** `E-04`
- **Scope:** `docker/gnucobol/Dockerfile`, `backend/cobolstudio/edgecase/adapters.py` (or `sandbox.py`), `backend/tests/edgecase/test_sandbox.py`
- **Expected Outcome:** Ensures all COBOL / untrusted executions run with `--network none`, CPU/memory/PIDs limits, read-only root FS + tmpfs, and strict timeouts.
- **How to Test:**
  - `make cobol-image` succeeds; sandbox test confirms network access is blocked and timeout kills runaway processes.

### `I-06`: End-to-End Demo Verification & Cache Recording
- **Branch:** `chore/i-06-demo-verify` · **Depends on:** `C-08`, `E-05`, `W-06`, `I-04`
- **Scope:** `backend/cobolstudio/ai/cache.py`, `docs/plan.md` §4 demo script
- **Expected Outcome:** Full 3-minute demo workflow (`LOANCALC.cbl` compile error → AI explain → Simulator COMP-3 trace → Visualiser CFG + rule accept → EDGECASE 200 cases on `loancalc.py` → Failure Analyst → apply fix → all pass + save regression) runs smoothly locally, with cached AI responses as demo-day fallback.
- **How to Test:**
  - Dry-run the 7-step demo script in `docs/plan.md` §4 from `make dev-api` + `make dev-web` and confirm every step succeeds.

### `I-07`: Submission Package (`AI_TOOLS.md`, Demo Video, Live Criteria Check)
- **Branch:** `docs/i-07-submission` · **Depends on:** `I-06`
- **Scope:** `AI_TOOLS.md`, submission template, demo video (~3 min)
- **Expected Outcome:** Track & judging criteria confirmed on `hack.devfest.lk` (`docs/plan.md` §0 TODO resolved), `AI_TOOLS.md` complete, ≈3-minute demo video recorded (Wed 9 Dec), and submission uploaded by Thu 10 Dec 6:00 PM.
- **How to Test:**
  - Checklist in `docs/plan.md` §11 (Success Criteria) 100% checked off.
