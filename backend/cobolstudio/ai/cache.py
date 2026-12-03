"""Deterministic response cache: lets the demo replay recorded Gemini answers with no network."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError


def make_key(agent: str, payload: dict[str, Any]) -> str:
    """Stable key for (agent, request payload). Key order in payload does not matter."""
    canonical = json.dumps({"agent": agent, "payload": payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, directory: str | Path) -> None:
        self._dir = Path(directory)

    def _path(self, key: str) -> Path:
        return self._dir / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def get_model[T: BaseModel](self, key: str, model_cls: type[T]) -> T | None:
        """Typed read. A corrupt or outdated entry counts as a miss instead of an error."""
        data = self.get(key)
        if data is None:
            return None
        try:
            return model_cls.model_validate(data)
        except ValidationError:
            return None

    def put(self, key: str, value: dict[str, Any]) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        fd, tmp = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp, self._path(key))  # atomic: readers never see a half-written file
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
