# AI Tools Log

Required by DevFest AI Kasthiram 2026 submission rules: list every AI tool used during development and explain how it helped.

## AI Tools Used

| Tool | Role in Development | How We Verified Outputs |
|---|---|---|
| **Claude Code** | Planning (`docs/plan.md` v2.0), repo scaffold, Day-1 Pydantic contracts, schema/TS generation, guard hooks | Human review of contracts and architecture; `pytest`, `ruff`, `tsc`, `next build`, GnuCOBOL hello-world check |
| **Antigravity (Gemini)** | Codebase audit, `.github/` CI & templates, `docs/contracts.md`, `docs/tasks.md`, repo docs | Human review of task split and CI gates; `ruff`, `pytest`, `npm run lint`, `npm run typecheck`, `npm run build` |
| **Claude Code (Claude Sonnet 5.5)** | Member 4 area: `backend/cobolstudio/ai/` (grounding tools, citation verifier, response cache, Code Analyst, Failure Analyst, rule catalogue) and `backend/cobolstudio/api/` (AI routes, error model, body limit) with their tests | Member 4 reviewed every change; `ruff`, `pytest` (AI tests use a mocked model, no network), `make check`; behaviour checked against the contracts in `contracts/examples/` |
| **Google Gemini API + ADK** *(runtime product)* | Code Analyst (paragraph/error explanations, business-rule proposals) and Failure Analyst (discrepancy root cause, edge-case suggestions) | Deterministic citation verifier (`verify.py`), Pydantic schema validation, and deterministic execution in EDGECASE |
| **Cursor Grok** | Member 2 data model and EDGECASE (`D-01`, `D-02`, `E-01`..`E-06`) | Backend `pytest` and `ruff`. Loan results checked against `loancalc_fixed.py`. GnuCOBOL Docker was not running on this machine. |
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
| Demo fallback | `ai/cache.py` | Recorded responses can be replayed with no network (`COBOLSTUDIO_AI_CACHE_ONLY=1`). |

Open item for `I-06`: record real Gemini responses into the cache and confirm a live call end to end.
