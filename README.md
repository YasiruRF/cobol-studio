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

## Deployment (containers)

Two images, both built from the repo root. Each Dockerfile has its own `Dockerfile.dockerignore`, so only the needed folders go into the build and `.env*` files never do.

```bash
docker compose -f docker/compose.yml up --build   # web on :3000, API reachable only through web's /api proxy
```

| Image | Dockerfile | Listens on | Health |
|---|---|---|---|
| API (FastAPI) | `docker/backend/Dockerfile` | `$PORT` (8000) | `GET /api/health` |
| Studio UI (Next.js) | `docker/web/Dockerfile` | `$PORT` (3000) | `GET /` |

**Environment** (set it in the host's secret/env settings or `backend/.env`; never bake it into an image):

| Variable | Service | Default | Meaning |
|---|---|---|---|
| `GEMINI_API_KEY` | backend | none | Gemini key. Without it, only cached AI answers are served (503 `AI_UNAVAILABLE` otherwise). |
| `GEMINI_MODEL` | backend | `gemini-2.5-flash` | Model name passed to Google ADK. |
| `COBOLSTUDIO_AI_CACHE_DIR` | backend | `/data/ai_cache` in the image | Recorded AI answers. Mount a volume so they survive restarts. |
| `COBOLSTUDIO_AI_CACHE_ONLY` | backend | `0` | `1` = never call Gemini; answer from the cache only (demo fallback). |
| `COBOLSTUDIO_AI_RPM` | backend | `10` | Live Gemini calls per minute per process; over it the API answers 429 `AI_RATE_LIMITED`. Cache hits don't count. |
| `COBOLSTUDIO_AI_MAX_CONCURRENCY` | backend | `2` | Live Gemini calls in flight at once. |
| `API_URL` | web, **build arg** | `http://backend:8000` | Backend base URL for the `/api/*` proxy. Next.js fixes rewrites at build time, so rebuild the web image when it changes. |
| `PORT` | both | 8000 / 3000 | Port to listen on. |

**On a hosting platform (e.g. RoarAI):** deploy the backend from `docker/backend/Dockerfile` and set `GEMINI_API_KEY` as a secret; deploy the web app from `docker/web/Dockerfile` with the build argument `API_URL` set to the backend's URL. Both builds use the repo root as their context. Serve only the web app publicly if the platform supports private services.

**Known limit:** EDGECASE runs COBOL by starting a sandboxed `cobolstudio/gnucobol` container (`docker run`), so COBOL-side EDGECASE runs need a host with a Docker daemon. Compile, Run (interpreter), Layout and the AI routes work in the containers above without one.
