"""AI layer configuration. The Gemini key comes from the environment only and is never logged or returned."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_CACHE_DIR = ".ai_cache"


class MissingApiKeyError(RuntimeError):
    """Raised when a live model call is attempted without GEMINI_API_KEY."""


@dataclass(frozen=True)
class AiConfig:
    model: str = DEFAULT_MODEL
    cache_dir: str = DEFAULT_CACHE_DIR
    use_cache_only: bool = False
    api_key: str | None = field(default=None, repr=False)

    def require_api_key(self) -> str:
        if not self.api_key:
            raise MissingApiKeyError("GEMINI_API_KEY is not set")
        return self.api_key


def load_config(env: dict[str, str] | None = None) -> AiConfig:
    """Build config from env: GEMINI_API_KEY, GEMINI_MODEL, COBOLSTUDIO_AI_CACHE_DIR/_CACHE_ONLY."""
    e = os.environ if env is None else env
    return AiConfig(
        model=e.get("GEMINI_MODEL") or DEFAULT_MODEL,
        cache_dir=e.get("COBOLSTUDIO_AI_CACHE_DIR") or DEFAULT_CACHE_DIR,
        use_cache_only=e.get("COBOLSTUDIO_AI_CACHE_ONLY", "").lower() in {"1", "true", "yes"},
        api_key=e.get("GEMINI_API_KEY") or None,
    )
