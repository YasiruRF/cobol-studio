"""FastAPI entrypoint: `uv run uvicorn cobolstudio.api.app:app --reload` (from backend/)."""

import os
import shutil

from fastapi import FastAPI

from cobolstudio import __version__
from cobolstudio.contracts.api import Health

app = FastAPI(title="COBOL Studio API", version=__version__)


@app.get("/api/health", response_model=Health)
def health() -> Health:
    return Health(
        version=__version__,
        gnucobol=shutil.which("cobc") is not None or bool(os.environ.get("COBC_DOCKER_IMAGE")),
        gemini=bool(os.environ.get("GEMINI_API_KEY")),
    )
