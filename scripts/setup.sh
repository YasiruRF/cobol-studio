#!/usr/bin/env bash
# One-time setup after cloning. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v uv >/dev/null || { echo "Install uv: https://docs.astral.sh/uv/"; exit 1; }
command -v npm >/dev/null || { echo "Install Node 22+"; exit 1; }

echo "→ backend deps";   (cd backend && uv sync)
echo "→ web deps";       (cd web && npm ci)
echo "→ git hooks";      uv tool install -q pre-commit >/dev/null 2>&1 || true
pre-commit install --install-hooks
pre-commit install --hook-type pre-push
[ -f backend/.env ] || { cp .env.example backend/.env; echo "→ created backend/.env (fill GEMINI_API_KEY)"; }
if command -v docker >/dev/null; then echo "→ GnuCOBOL image"; make cobol-image >/dev/null; else echo "! docker missing: GnuCOBOL oracle unavailable"; fi
echo "✓ setup done. Read AGENTS.md, then docs/tasks.md."
