# AI Tools Log

Required by DevFest AI Kasthiram 2026 submission rules: list every AI tool used during development and explain how it helped.

## AI Tools Used

| Tool | Role in Development | How We Verified Outputs |
|---|---|---|
| **Claude Code** | Planning (`docs/plan.md` v2.0), repo scaffold, Day-1 Pydantic contracts, schema/TS generation, guard hooks | Human review of contracts and architecture; `pytest`, `ruff`, `tsc`, `next build`, GnuCOBOL hello-world check |
| **Antigravity (Gemini)** | Codebase audit, `.github/` CI & templates, `docs/contracts.md`, `docs/tasks.md`, repo docs | Human review of task split and CI gates; `ruff`, `pytest`, `npm run lint`, `npm run typecheck`, `npm run build` |
| **Claude Code (Claude Sonnet 5.5, Claude Opus 5.5)** | Member 4 area: `backend/cobolstudio/ai/` (grounding tools, citation verifier, response cache, Code Analyst, Failure Analyst, rule catalogue), `backend/cobolstudio/api/` (all 7 routes incl. `/api/run` on the interpreter, error model, body limit, adapter allowlist, step-limit cap), I-05 sandbox hardening in `edgecase/adapters.py`, I-06 demo cache recorder (`backend/scripts/record_demo_ai.py`), with their tests. Also used to review each diff for bugs before the PR (found and fixed: containers left running after a timeout, a cache key that could never hit for discrepancy explanations, an unbounded `step_limit` that could exhaust memory) | Member 4 reviewed every change; `ruff`, `pytest` (AI tests use a mocked model, no network), `make check`; sandbox and EDGECASE checked against real GnuCOBOL in Docker (no network, read-only root, non-root, runaway container killed); behaviour checked against `contracts/examples/` |
| **Google Gemini API + ADK** *(runtime product)* | Code Analyst (paragraph/error explanations, business-rule proposals) and Failure Analyst (discrepancy root cause, edge-case suggestions) | Deterministic citation verifier (`verify.py`), Pydantic schema validation, and deterministic execution in EDGECASE |
| **Cursor Grok** | Member 2 data model and EDGECASE (`D-01`, `D-02`, `E-01`..`E-06`) | Backend `pytest` and `ruff`. Loan results checked against `loancalc_fixed.py`. GnuCOBOL Docker was not running on this machine. |
| **Claude Code (submission)** | I-07: recorded the demo video on the live deployment (Playwright), edited it (ffmpeg), drafted `docs/submission/` (template answers, architecture diagram, video script); found and fixed the live EDGECASE crash (the deployed backend could not run the compiled COBOL from `/tmp`; fixed by setting `TMPDIR` on the Roar app) | Team to review the video and every submission answer before submitting; live EDGECASE re-run after the fix (no crashes; ROUNDING, TRUNCATION, SIGN and PRECISION found) |
| **Kokoro-82M** *(open-weight text-to-speech)* | Voiceover for the demo video, generated from the script in `docs/submission/video-script.md` | Team to listen to the final cut before submitting; script facts checked against cited sources |
| **OpenAI Codex** | C-07 IR interpreter, trace emission, and interpreter tests | Backend Ruff; 219 core, EDGECASE, and contract tests; interpreter output matched the recorded GnuCOBOL control-flow fixture. Human review pending. |

> Add a row or update entries in your PR whenever you use a new AI tool or assistant.

## How AI is used at runtime, and the guardrails

Gemini (through Google ADK) **explains and proposes**. It never decides pass or fail: every verdict in EDGECASE comes from deterministic code.

| Guardrail | Where | What it enforces |
|---|---|---|
| Read-only grounding tools | `ai/tools.py` | Agents can only read IR, source lines, trace events, discrepancies and mappings. No tool writes files or runs commands. |
| Citation verifier | `ai/verify.py` | Every cited source line, trace step, discrepancy id and IR id is checked. A claim with a missing or invalid citation is kept but marked `verified=False` and shown as "unverified". Malformed citations are dropped, not fatal. A proposed business rule with no valid citation is dropped and logged. The model cannot mark its own claims verified. |
| Untrusted input | `ai/tools.py` (`wrap_untrusted`) | COBOL source, comments and program data (IR, trace, discrepancy and diagnostic values, every grounding-tool result) are wrapped in delimiters with a notice to never follow instructions inside. Embedded delimiters are stripped and labels (filenames) are reduced to one line without `<` or `>`. |
| Structured output | `ai/llm.py` | Replies are validated with Pydantic and retried once, then rejected as `AI_BAD_OUTPUT`. |
| Proposed test cases | `ai/failure_analyst.py` | AI-suggested cases (`origin="ai_suggested"`) must use known input fields and decimal strings, are deduplicated and capped, and are run by the deterministic EDGECASE runner. |
| Secrets | `ai/config.py` | `GEMINI_API_KEY` comes from the environment only and is never logged or returned. |
| Demo fallback | `ai/cache.py`, `scripts/record_demo_ai.py` | Recorded responses replay with no network (`COBOLSTUDIO_AI_CACHE_ONLY=1`). Keys follow the request, the source and the target's data (trace, discrepancies), not per-request ids. The recorder replays every demo request offline and reports `N of N answered`. |

## Guardrails around untrusted code (not AI, but they protect the AI demo)

| Guardrail | Where | What it enforces |
|---|---|---|
| Adapter allowlist | `api/guard.py` | `/api/edgecase/run` only runs `python samples/*.py` and `samples/*.cbl`; anything else is `400 ADAPTER_NOT_ALLOWED`. |
| COBOL sandbox | `edgecase/adapters.py` | GnuCOBOL runs in Docker with no network, 256 MB memory and no extra swap, 1 CPU, 64 processes, read-only root with a small `/tmp`, no capabilities, no privilege escalation, as a non-root user. A timed-out container is killed. |
| No secrets for candidates | `edgecase/adapters.py` | Command adapters get the host environment minus secrets (allowlist), so a candidate cannot read `GEMINI_API_KEY`. |
| Bounded runs | `api/routes_core.py` | `/api/run` refuses `step_limit` above 200,000; EDGECASE runs have a 120 s budget. |
