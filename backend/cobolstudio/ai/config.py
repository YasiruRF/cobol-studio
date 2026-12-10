"""AI layer configuration. The Gemini key comes from the environment only and is never logged or returned."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_MODEL = "gemini-2.5-flash"
ROAR_DEFAULT_MODEL = "gemini-3.8-flash"  # cheapest Gemini on Roar AI
DEFAULT_CACHE_DIR = ".ai_cache"
DEFAULT_RPM = 10  # live model calls per minute, per process (Gemini free tier allows ~10/min for flash)
DEFAULT_CONCURRENCY = 2


class MissingApiKeyError(RuntimeError):
    """Raised when a live model call is attempted without GEMINI_API_KEY."""


@dataclass(frozen=True)
class AiConfig:
    model: str = DEFAULT_MODEL
    cache_dir: str = DEFAULT_CACHE_DIR
    use_cache_only: bool = False
    requests_per_minute: int = DEFAULT_RPM
    max_concurrency: int = DEFAULT_CONCURRENCY
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None  # set: call Gemini through an OpenAI-compatible gateway (Roar AI)

    def require_api_key(self) -> str:
        if not self.api_key:
            raise MissingApiKeyError("GEMINI_API_KEY is not set")
        return self.api_key


def _positive_int(value: str | None, default: int) -> int:
    try:
        number = int(value) if value else default
    except ValueError:
        return default
    return number if number >= 1 else default


def load_config(env: dict[str, str] | None = None) -> AiConfig:
    """Build config from env: GEMINI_API_KEY, GEMINI_MODEL, COBOLSTUDIO_AI_CACHE_DIR/_CACHE_ONLY,
    COBOLSTUDIO_AI_RPM, COBOLSTUDIO_AI_MAX_CONCURRENCY.

    On Roar AI hosting, ROAR_API_KEY + ROAR_BASE_URL are set and take precedence over GEMINI_API_KEY.
    """
    e = os.environ if env is None else env
    roar = bool(e.get("ROAR_API_KEY") and e.get("ROAR_BASE_URL"))
    return AiConfig(
        requests_per_minute=_positive_int(e.get("COBOLSTUDIO_AI_RPM"), DEFAULT_RPM),
        max_concurrency=_positive_int(e.get("COBOLSTUDIO_AI_MAX_CONCURRENCY"), DEFAULT_CONCURRENCY),
        model=e.get("GEMINI_MODEL") or (ROAR_DEFAULT_MODEL if roar else DEFAULT_MODEL),
        cache_dir=e.get("COBOLSTUDIO_AI_CACHE_DIR") or DEFAULT_CACHE_DIR,
        use_cache_only=e.get("COBOLSTUDIO_AI_CACHE_ONLY", "").lower() in {"1", "true", "yes"},
        api_key=(e.get("ROAR_API_KEY") if roar else e.get("GEMINI_API_KEY")) or None,
        base_url=e.get("ROAR_BASE_URL") if roar else None,
    )
