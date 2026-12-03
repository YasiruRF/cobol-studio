# COBOL Studio

**A Modern Engineering Environment for Legacy Software** — DevFest AI Kasthiram 2026 entry.

COBOL Studio lets a junior engineer compile, run, watch, and understand legacy COBOL, then **prove where a modern replacement behaves differently**. Gemini (via Google ADK) explains the code and failures; deterministic engines decide what is true.

## Quickstart

```bash
# 1. One-time setup (installs uv/npm deps, pre-commit hooks, backend/.env, GnuCOBOL Docker image)
make setup

# 2. Add your Gemini key to backend/.env (never commit it)
# GEMINI_API_KEY=...

# 3. Run backend (:8000) and web UI (:3000) in two terminals
make dev-api
make dev-web
```

Run `make check` before pushing any branch — it executes everything CI runs (`contracts`, `lint`, `test`, `web-check`, and contract-sync check).

## Repo Layout

| Path | Purpose |
|---|---|
| `docs/plan.md` | Product definition, architecture, demo script, schedule |
| `docs/tasks.md` | Task breakdown, owners, expected outcomes, verification |
| `docs/contracts.md` | Day-1 shared contracts, adapter protocol, diagnostic codes |
| `AGENTS.md` | Canonical rules for all humans and AI agents |
| `backend/cobolstudio/contracts/` | Pydantic source-of-truth contracts (`CONTRACTS_VERSION = 0.2.0`) |
| `backend/cobolstudio/core/` | Preprocessor, compiler, IR, interpreter, `datamodel/` |
| `backend/cobolstudio/edgecase/` | Differential testing engine (lint, generator, adapters, comparator) |
| `backend/cobolstudio/ai/` | Gemini + Google ADK agents, grounding tools, citation verifier |
| `backend/cobolstudio/api/` | FastAPI routes (`/api/*`) |
| `web/` | Next.js 16 Studio UI (Monaco + React Flow + Tailwind 4) |
| `docker/gnucobol/` | Containerised GnuCOBOL 3.x reference oracle |
| `samples/` | COBOL programs, copybooks, conformance tests, modern ports |

## Common Commands

```bash
make help        # List all targets
make check       # Full CI check locally
make test        # Backend pytest
make lint        # Ruff + ESLint
make web-check   # TypeScript typecheck + Next.js build
make contracts   # Regenerate JSON Schema + TS types from Pydantic models
make cobol-image # Build cobolstudio/gnucobol:latest
```
