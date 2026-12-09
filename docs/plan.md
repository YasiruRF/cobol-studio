# COBOL STUDIO

### A Modern Engineering Environment for Legacy Software

**Product Definition, Technical Design & Delivery Plan** · Version 2.0 · Status: Final
Event: DevFest AI Kasthiram 2026 (GDG Sri Lanka) · Team of 4

---

# 0. Competition Requirements

| Item | Requirement | How we meet it |
|---|---|---|
| Core rule | "Working prototype with at least one Google AI product at its core" | Gemini via Google ADK powers explanation, business-rule extraction and failure analysis |
| Team | 2–4 members, locked **5 Dec 11:59 PM** | 4 members registered before 5 Dec |
| Submission | Template + short demo video + code, by **Thu 10 Dec 11:59 PM** | Video recorded 9 Dec, submit 10 Dec by 6 PM |
| AI coding tools | "List every AI tool you used… be ready to explain how it helped" | Maintain `AI_TOOLS.md` from day 1 |
| Hosting | Not required (video is enough) | Docker + Cloud Run if time allows |
| Finalists | Announced 21 Dec, present in person 3 Jan (Colombo) | Phase 2 roadmap (§10) for the stage demo |
| Tracks / judging | Not confirmed (page lists 4 tracks, revealed 21 Nov) | **TODO: confirm track and judging criteria on the live site** |

---

# 1. Problem & Pitch

**The future-of-work problem:** Trillions of dollars of daily transactions still run on COBOL. The engineers who wrote it are retiring, and the people who inherit it cannot safely understand, change or replace it. Modernisation projects fail *silently*: the new system looks right but rounds, truncates or signs numbers differently from the old one.

**Pitch:**
> COBOL Studio lets a junior engineer compile, run, watch and understand legacy COBOL, then **prove where a modern replacement behaves differently**. Gemini explains the code and the failures; deterministic engines decide what is true.

**Principles**
1. **Deterministic engines decide, AI explains.** Equivalence verdicts come only from executed tests, never from an LLM.
2. **Facts vs interpretation.** Every AI statement is labelled and cites source lines or trace steps.
3. **Discrepancy detection, not proof.** Differential testing finds differences on tested inputs; it cannot prove equivalence. We say so.
4. **Knowledge capture.** The expert's knowledge is preserved as a reviewed business-rule catalogue and a regression suite.

---

# 2. Architecture

```
            COBOL source + copybooks
                     │
             ┌───────▼────────┐
             │ 0. Preprocessor │  fixed format, COPY, comments
             └───────┬────────┘
             ┌───────▼────────┐
             │  1. Compiler    │  lexer → parser → AST → semantic → IR
             └───────┬────────┘
                     │  COBOL-IR (JSON)  ◄── shared contract
     ┌───────────────┼──────────────────────────┐
┌────▼─────┐   ┌─────▼──────┐            ┌──────▼──────┐
│2. Inter- │──►│ 3. Simul-  │            │5. EDGECASE  │◄── modern impl
│  preter  │   │   ator     │            │ (diff test) │    (adapter)
└────┬─────┘   └─────┬──────┘            └──────┬──────┘
     │  trace events │                          │ discrepancies
     └──────┬────────┘                          │
     ┌──────▼────────┐                          │
     │4. Visualiser  │                          │
     └──────┬────────┘                          │
            └──────────────┬───────────────────┘
                   ┌───────▼────────┐
                   │ 6. AI layer    │ Gemini + ADK (grounded on IR/trace/diffs)
                   └────────────────┘
   Oracle: GnuCOBOL (conformance + EDGECASE fallback executor)
   Shell: Studio UI · Sandbox: containerised execution
```

The five product components from v1 are kept. v2 adds the parts they depend on: **Preprocessor, Data Model, AI layer, Oracle, Adapter, Sandbox**.

---

# 3. Components

## 3.0 Preprocessor
- Fixed-format handling (sequence area cols 1–6, indicator col 7, code cols 8–72), comment/continuation lines.
- `COPY` expansion from a copybook directory. `REPLACE` is out of scope for the MVP.
- Keeps a source map so every token knows its original file:line.

## 3.1 Compiler (custom, Python)
**Decision:** a hand-written recursive-descent compiler for a defined COBOL subset. It does not use or repurpose GnuCOBOL, which compiles to C and exposes no reusable IR, and it does not use ProLeap/ANTLR (Java, slow Python runtime). GnuCOBOL is used only as the reference oracle.

Pipeline: `lexer → parser → AST → semantic analysis → IR lowering`
- **Semantic:** symbol table, qualified names (`X OF Y`), level-number hierarchy, PIC parsing, storage layout (offsets/lengths), type checks.
- **Diagnostics:** error codes with file:line:col and a hint (these feed the Gemini "explain this error" feature).

**Supported subset (MVP)**
- Divisions: IDENTIFICATION, ENVIRONMENT (minimal), DATA (WORKING-STORAGE, LINKAGE minimal), PROCEDURE.
- Data: levels 01–49, 77, 88 (condition names), `PIC 9 X A S V P`, `VALUE`, `OCCURS` (fixed), `REDEFINES`, `USAGE DISPLAY | COMP | COMP-3`.
- Statements: `MOVE`, `COMPUTE`, `ADD/SUBTRACT/MULTIPLY/DIVIDE` (with `GIVING`, `ROUNDED`, `ON SIZE ERROR`), `IF/ELSE`, `EVALUATE`, `PERFORM` (paragraph, `THRU`, `TIMES`, `UNTIL`, `VARYING`), `DISPLAY`, `ACCEPT`, `STOP RUN`, `GOBACK`.
- Out of scope: CICS, EXEC SQL, JCL, EBCDIC, indexed files, `ALTER`, `GO TO DEPENDING`, report writer.

## 3.2 Data Model (shared runtime spec)
The core of correctness, used by the compiler (layout), interpreter (execution) and EDGECASE (record encoding).
- Storage is a **byte buffer** per program; every field is `(offset, length, usage, pic)`. REDEFINES and group MOVEs work naturally.
- Numeric semantics use Python `decimal` (never float): implied decimal `V`, sign handling, **high-order truncation on MOVE/arithmetic**, `ROUNDED` (half-up away from zero), `ON SIZE ERROR`.
- Encodings: DISPLAY (zoned, trailing sign overpunch), COMP (big-endian binary), COMP-3 (packed BCD, sign nibble C/D/F).

## 3.3 IR (COBOL-IR)
JSON-serialisable and versioned (`ir_version`). Every instruction carries `src: {file, line, col}`.
```
Program { id, fields: [Field], conditions: [Cond88], paragraphs: [Paragraph] }
Field   { id, name, level, parent, offset, length, usage, pic{digits,scale,signed}, occurs, redefines, value }
Paragraph { name, blocks: [BasicBlock] }
BasicBlock { id, instrs: [Instr], next: [blockId] }
Instr: MOVE | COMPUTE{target, expr, rounded, on_size_error} | BRANCH{cond, t, f} | JUMP
     | PERFORM{para, thru, kind, ...} | RETURN | DISPLAY | ACCEPT | STOP
```
Basic blocks give the visualiser a control-flow graph directly.

## 3.4 Interpreter
- Executes the IR against the Data Model. It has a paragraph call stack (handling PERFORM return semantics) and step and time limits.
- Emits a **trace event** per instruction: `{step, src, para, block, instr, changes:[{field, before_bytes, after_bytes, before_val, after_val}]}`.
- Conformance: every test program runs under both our interpreter and GnuCOBOL, and stdout must match.

## 3.5 Simulator
Built on the recorded trace, so rewind is an index into the trace.
- Run / pause / step / step-over / run-to-breakpoint / **rewind**.
- Variable inspector showing both decoded value and **raw bytes** (hex). The COMP-3 view is a showcase.
- Call-stack (PERFORM) view and current-line highlight in the editor.

## 3.6 Visualiser
- **Control flow:** paragraph graph plus basic-block CFG, with the executed path overlaid from the trace.
- **Data flow:** which statements read and write each field, and input-to-output lineage for a selected output field.
- **Business-rule catalogue (knowledge capture):** Gemini proposes rules per paragraph ("Late fee = 2% if days overdue > 30"), each citing lines. A human marks each rule *accepted / edited / rejected*, and the catalogue exports as Markdown. Facts derived from code (deterministic) and AI interpretations are visually distinct.

## 3.7 EDGECASE: Compatibility Testing
1. **Schema analysis:** copybook → record layout JSON (reuses compiler + Data Model). Modern side is described as a JSON schema with a field mapping (`COBOL field ↔ JSON path`).
2. **Compatibility lint (static):** flags risky mappings: COMP-3 → float, `S9(7)V99` → int, PIC X length vs string length, implied decimals, signed vs unsigned.
3. **Edge-case generation (deterministic, from PIC):** zero, ±smallest unit, ±max, max+1 (overflow), values at `.xx5` rounding boundaries, negative zero, all-9s, spaces/low-values in numeric fields, max-length and over-length strings. **Gemini adds semantic cases** (e.g. leap-year dates, month-end, zero-balance accounts). These are executed like any other case and never trusted on their own.
4. **Differential execution:** each case is run through the COBOL program (our interpreter *and* GnuCOBOL) and through the modern implementation.
5. **Comparison:** field by field with exact decimals. Each discrepancy is classified as `ROUNDING | TRUNCATION | OVERFLOW | SIGN | PRECISION | FORMAT | CRASH`.
6. **Failure investigation:** input, expected, actual, differing field, the COBOL trace at that input (opens in Simulator), a reproduction command, and a Gemini explanation.
7. **Regression:** any discrepancy can be saved as a test case (JSON) and re-run as a suite in one click.

**Adapter contract.** Any implementation is a command that reads one JSON input object on stdin and writes one JSON output object on stdout. COBOL programs get an automatic wrapper (JSON ↔ fixed-width record). This keeps Python, Java or HTTP services pluggable.

## 3.8 AI Layer (Google Gemini + ADK)
Two ADK agents with tool access to deterministic data only:

| Agent | Tools | Produces |
|---|---|---|
| **Code Analyst** | `get_ir(para)`, `get_source(lines)`, `get_trace(range)`, `get_dataflow(field)` | Paragraph explanations, business-rule proposals, compiler-error explanations |
| **Failure Analyst** | `get_discrepancy(id)`, `get_trace_at(case)`, `get_mapping()`, `propose_cases()` | Root-cause explanation of a diff, suggested fix in the modern code, new edge cases to run |

Rules: answers must cite `file:line` or `trace step`. Uncited claims are shown as "unverified". AI never sets a pass/fail verdict.

## 3.9 Studio Shell & Sandbox
- Next.js UI: Monaco editor (COBOL syntax), panels for Diagnostics, Simulator, Visualiser, EDGECASE.
- Execution runs in a container (no network, CPU and time limits, memory limits, read-only FS except temp). The interpreter also enforces a step limit.

---

# 4. Demo Scenario (everything is built toward this)

**"Loan interest modernisation"**
- `LOANCALC.cbl`: computes monthly interest and late fees on `PIC S9(7)V99 COMP-3` balances using `COMPUTE ... ROUNDED`, with a silent high-order truncation case.
- `loancalc.py`: a realistic "modern port" with real-world bugs: `float` arithmetic, Python `round()` (banker's rounding), no truncation, sign lost on negative balances.

**Demo script (≈3 min video)**
1. The problem: experts retire, and replacements fail silently (20s).
2. Open `LOANCALC.cbl`, compile, and Gemini explains a compiler error a junior made (20s).
3. Run it in the Simulator: step through and watch the COMP-3 bytes change (30s).
4. Visualiser: CFG plus the business-rule catalogue, with one rule accepted by a human (30s).
5. EDGECASE: load the Python port. The lint flags COMP-3→float. It generates 200 cases and finds rounding, truncation and sign discrepancies (40s).
6. Click a discrepancy: the trace opens at the failing step, and the Failure Analyst explains it and suggests a fix (30s).
7. Apply the fix, re-run, the cases pass, and they're saved as regression tests. Closing line (10s).

**Demo-day AI fallback (I-06).** Gemini answers are cached by request + source + target data, so a recorded answer replays only for the same input:
- Step 2 typo is exactly `BALANCE * RATE.` → `BALANCE * RAET.` in `LOANCALC.cbl` (gives `CS3010` at line 16).
- Steps 5-6 use the studio's EDGECASE request (seed 0, 50 cases, COBOL reference); any discrepancy can be clicked.
- Record once on the demo machine: `cd backend && GEMINI_API_KEY=... uv run python scripts/record_demo_ai.py` (needs `make cobol-image`). It ends with an offline replay of every request; it must say `N of N AI requests answered (cache only)`.
- If the network is unreliable on the day, start the API with `COBOLSTUDIO_AI_CACHE_ONLY=1 make dev-api`.

---

# 5. Technology Stack

| Layer | Choice |
|---|---|
| Frontend | Next.js + TypeScript, Monaco Editor, React Flow (graphs) |
| Backend | Python 3.12 + FastAPI |
| Compiler / IR / Interpreter | Custom Python (`decimal`), no parser generator |
| Oracle | GnuCOBOL 3.x (in Docker) |
| AI | Gemini API (Google AI Studio key) + Google ADK |
| Storage | SQLite / JSON files (projects, regression suites) |
| Isolation | Docker container per run |
| Deploy (optional) | Cloud Run |
| Tests | pytest + golden-output conformance suite |

---

# 6. Day-1 Contracts (frozen by end of 1 Dec)
1. `ir.schema.json`: COBOL-IR (§3.3)
2. `layout.schema.json`: record layout from copybook
3. `trace.schema.json`: trace events (§3.4)
4. `testcase.schema.json` / `result.schema.json`: EDGECASE cases, results, discrepancies
5. Adapter contract (§3.7)
6. REST API surface: `/compile`, `/run`, `/trace`, `/edgecase/run`, `/ai/explain`, `/ai/failure`

Changing a contract after day 1 requires agreement from the whole team.

---

# 7. Team & Ownership

| Person | Owns |
|---|---|
| **Lead** | Preprocessor, compiler, IR, Data Model, interpreter (the critical path); final integration |
| **Member 2** | EDGECASE: layout, lint, generator, harness, comparison, regression; demo programs (`LOANCALC.cbl`, `loancalc.py`) |
| **Member 3** | Studio UI: editor, simulator panel, visualiser graphs, EDGECASE report |
| **Member 4** | AI layer (ADK agents, grounding, rule catalogue), GnuCOBOL/Docker/sandbox, `AI_TOOLS.md`, submission template, video |

**Decoupling:** EDGECASE runs COBOL via **GnuCOBOL from day 1**, so it never blocks on our interpreter. When the interpreter passes conformance, EDGECASE runs both executors.

---

# 8. Schedule (submission Thu 10 Dec, 11:59 PM)

| Date | Milestone |
|---|---|
| Mon 30 Nov | Plan final, repo, roles, team registered |
| Tue 1 Dec | Contracts frozen; GnuCOBOL in Docker; demo programs written |
| Wed 2 – Thu 3 Dec | Preprocessor + parser + data division layout; EDGECASE generator + harness on GnuCOBOL; UI shell; ADK agent skeleton |
| **Fri 4 Dec** | **Checkpoint 1:** EDGECASE finds the rounding bug end-to-end via CLI; compiler emits IR for `LOANCALC` |
| **Sat 5 Dec** | **Team registration locks.** Interpreter runs `LOANCALC` and matches GnuCOBOL |
| Sun 6 – Mon 7 Dec | Simulator + trace UI; CFG; Failure Analyst; rule catalogue |
| **Mon 7 Dec (EOD)** | **Checkpoint 2:** full demo script works locally |
| **Tue 8 Dec** | **Feature freeze.** Bug fixes, conformance tests, README |
| Wed 9 Dec | Record video; fill submission template; `AI_TOOLS.md` |
| Thu 10 Dec | Submit by **6 PM** (6h buffer) |

---

# 9. Risks & Fallbacks

| Risk | Fallback |
|---|---|
| Interpreter not conformant by 5 Dec | Simulator uses GnuCOBOL `-ftraceall` (paragraph-level trace); demo still works |
| Parser scope creep | Subset is fixed in §3.1; anything else gets a clean "unsupported" diagnostic |
| Gemini hallucination | Tool-grounded only; citation required; uncited = "unverified" label |
| Integration failure | Frozen contracts + Checkpoint 1/2 + daily 15-min sync |
| Rate limits / API outage on video day | Pre-record AI responses as fallback; cache responses |
| Judges ask "isn't this just IBM watsonx / AWS Blu Age?" | Those translate code; we **observe execution and test equivalence deterministically**, and run on a laptop with open tools |

---

# 10. Roadmap After Submission

**Finalist round (21 Dec → 3 Jan)**
- File I/O (sequential `READ/WRITE`, FD records)
- `CALL` between programs + program-architecture graph
- Gemini-generated modern port from IR, validated by EDGECASE ("AI writes, deterministic tests check")
- Hosted playground on Cloud Run with sandboxing

**Long term**
- EBCDIC, CICS/SQL stubs, more dialects (IBM Enterprise COBOL, Micro Focus)
- Java/HTTP adapters, database schema analysis
- IR optimisation and alternative backends
- Team features: shared projects, review workflow for the business-rule catalogue

---

# 11. Success Criteria (submission)
- `LOANCALC.cbl` compiles to IR and runs in our interpreter with output **identical to GnuCOBOL**.
- Conformance suite: ≥ 15 small programs pass against GnuCOBOL.
- EDGECASE detects **≥ 3 distinct discrepancy classes** in the Python port, and all pass after the fix.
- Every AI explanation in the demo cites source lines or trace steps.
- Demo video covers the full workflow in ≈ 3 minutes.

**Core proposition:** Making legacy software understandable, executable, observable and compatible with the future, so the next generation of engineers can safely inherit it.
