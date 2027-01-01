# COBOL Studio API (FastAPI). Build from the repo root:
#   docker build -f docker/backend/Dockerfile -t cobolstudio/backend .
# Layout mirrors the repo (/app/backend, /app/samples) because the API resolves samples/ from the
# package path (api/guard.py REPO). Secrets (GEMINI_API_KEY) come from the runtime environment only.
FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/cobolstudio ./cobolstudio
RUN uv sync --frozen --no-dev

FROM python:3.12-slim-bookworm
# GnuCOBOL in-image: EDGECASE calls cobc directly (COBC_LOCAL=1); hosts like Roar AI have no docker daemon.
RUN apt-get update \
 && apt-get install -y --no-install-recommends gnucobol3 \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app \
 && mkdir -p /data/ai_cache /data/tmp \
 && chown -R app /data
WORKDIR /app/backend
COPY --from=build /app/backend /app/backend
COPY samples /app/samples
ENV PATH="/app/backend/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    TMPDIR=/data/tmp \
    COBOLSTUDIO_AI_CACHE_DIR=/data/ai_cache \
    COBC_LOCAL=1 \
    PORT=8000
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=4)"
CMD ["sh", "-c", "exec uvicorn cobolstudio.api.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
