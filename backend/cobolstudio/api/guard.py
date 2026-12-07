"""Which adapters a /api/edgecase/run request may start.

AdapterSpec lets a caller name any command, and the EDGECASE runner executes it on this host. Over
HTTP that is remote code execution, so the API only runs repo-owned programs under `samples/`:
  - command adapters: exactly `[python|python3, samples/<...>.py]`, run with this server's interpreter;
  - COBOL adapters: a `samples/<...>.cbl|.cob` program and copybook dirs under `samples/`.
`cwd` must be unset; the runner gets the repo root. The CLI (`python -m cobolstudio.edgecase`) is
not limited by this: it runs with the local user's own permissions.
"""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

from cobolstudio.contracts.edgecase import AdapterSpec

from .errors import ApiException

REPO = Path(__file__).resolve().parents[3]
SAMPLES = "samples"
PYTHONS = {"python", "python3"}
COBOL_SUFFIXES = {".cbl", ".cob"}


def _refuse(spec: AdapterSpec, why: str) -> ApiException:
    return ApiException(400, "ADAPTER_NOT_ALLOWED", f"adapter {spec.name!r}: {why}")


def _in_samples(raw: str) -> bool:
    path = PurePosixPath(raw.replace("\\", "/"))
    return (
        not path.is_absolute()
        and ":" not in raw
        and ".." not in path.parts
        and len(path.parts) >= 2
        and path.parts[0] == SAMPLES
        and (REPO / path).resolve().is_relative_to((REPO / SAMPLES).resolve())
    )


def _sample_file(spec: AdapterSpec, raw: str, suffixes: set[str]) -> None:
    if not _in_samples(raw) or PurePosixPath(raw).suffix.lower() not in suffixes:
        raise _refuse(spec, f"{raw!r} must be a {'/'.join(sorted(suffixes))} file under {SAMPLES}/")
    if not (REPO / raw).is_file():
        raise _refuse(spec, f"{raw!r} does not exist")


def runnable(spec: AdapterSpec) -> AdapterSpec:
    """Return the spec to execute, or raise ApiException(400, ADAPTER_NOT_ALLOWED)."""
    if spec.cwd is not None:
        raise _refuse(spec, "cwd is not accepted over the API")
    if spec.kind == "command":
        if len(spec.command) != 2 or spec.command[0] not in PYTHONS:
            raise _refuse(spec, f"command must be [python, {SAMPLES}/<file>.py]")
        _sample_file(spec, spec.command[1], {".py"})
        return spec.model_copy(update={"command": [sys.executable, spec.command[1]], "cwd": str(REPO)})
    if spec.cobol is None:
        raise _refuse(spec, "a cobol adapter needs a cobol target")
    _sample_file(spec, spec.cobol.program, COBOL_SUFFIXES)
    for folder in spec.cobol.copybook_dirs:
        if not _in_samples(folder):
            raise _refuse(spec, f"copybook dir {folder!r} must be under {SAMPLES}/")
    return spec
