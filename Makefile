# One entry point for humans and agents. Run `make help`.
.PHONY: help setup contracts check test lint web-check dev-api dev-web cobol-image

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-14s %s\n", $$1, $$2}'

setup: ## Install everything + git hooks (run once after cloning)
	./scripts/setup.sh

contracts: ## Regenerate JSON Schema + TS types from backend/cobolstudio/contracts
	cd backend && uv run python scripts/export_contracts.py
	cd web && npm run -s gen:types

lint: ## Lint + format check (backend and web)
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd web && npm run -s lint

test: ## Backend tests
	cd backend && uv run pytest -q

web-check: ## Typecheck + build the web app
	cd web && npm run -s typecheck && npm run -s build

check: contracts lint test web-check ## EVERYTHING CI runs. Must pass before opening a PR.
	@git diff --quiet -- contracts web/src/types || (echo "Contracts drifted: commit the regenerated files." && exit 1)
	@echo "✓ all checks passed"

dev-api: ## Run FastAPI on :8000
	cd backend && uv run uvicorn cobolstudio.api.app:app --reload --port 8000

dev-web: ## Run Next.js on :3000 (proxies /api to :8000)
	cd web && npm run dev

cobol-image: ## Build the GnuCOBOL docker image
	docker build -t cobolstudio/gnucobol:latest docker/gnucobol
