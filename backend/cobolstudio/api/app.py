"""FastAPI entrypoint: `uv run uvicorn cobolstudio.api.app:app --reload` (from backend/)."""

import os
import shutil

from fastapi import FastAPI

from cobolstudio import __version__
from cobolstudio.ai.config import load_config
from cobolstudio.contracts.api import Health

from . import routes_ai, routes_core
from .errors import BodyLimitMiddleware, install_error_handlers
from .state import Workspace

app = FastAPI(title="COBOL Studio API", version=__version__)
app.state.workspace = Workspace()
app.add_middleware(BodyLimitMiddleware)
install_error_handlers(app)
app.include_router(routes_core.router)
app.include_router(routes_ai.router)


@app.get("/api/health", response_model=Health)
def health() -> Health:
    return Health(
        version=__version__,
        gnucobol=shutil.which("cobc") is not None or bool(os.environ.get("COBC_DOCKER_IMAGE")),
        gemini=load_config().api_key is not None,
    )
