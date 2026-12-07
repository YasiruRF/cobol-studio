# AI Tools Log

Required by DevFest AI Kasthiram 2026 submission rules: list every AI tool used during development and explain how it helped.

## AI Tools Used

| Tool | Role in Development | How We Verified Outputs |
|---|---|---|
| **Claude Code** | Planning (`docs/plan.md` v2.0), repo scaffold, Day-1 Pydantic contracts, schema/TS generation, guard hooks | Human review of contracts and architecture; `pytest`, `ruff`, `tsc`, `next build`, GnuCOBOL hello-world check |
| **Antigravity (Gemini)** | Codebase audit, `.github/` CI & templates, `docs/contracts.md`, `docs/tasks.md`, repo docs | Human review of task split and CI gates; `ruff`, `pytest`, `npm run lint`, `npm run typecheck`, `npm run build` |
| **Google Gemini API + ADK** *(runtime product)* | Code Analyst (paragraph/error explanations, business-rule proposals) and Failure Analyst (discrepancy root cause, edge-case suggestions) | Deterministic citation verifier (`verify.py`), Pydantic schema validation, and deterministic execution in EDGECASE |
| **Cursor Grok** | Member 2 data model and EDGECASE (`D-01`, `D-02`, `E-01`..`E-06`) | Backend `pytest` and `ruff`. Loan results checked against `loancalc_fixed.py`. GnuCOBOL Docker was not running on this machine. |
| **OpenAI Codex** | C-07 IR interpreter, trace emission, and interpreter tests | Backend Ruff; 219 core, EDGECASE, and contract tests; interpreter output matched the recorded GnuCOBOL control-flow fixture. Human review pending. |

> Add a row or update entries in your PR whenever you use a new AI tool or assistant.
