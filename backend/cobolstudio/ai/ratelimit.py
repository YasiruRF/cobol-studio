"""Process-wide limits on live model calls: a requests-per-minute token bucket, a concurrency cap,
and a short backoff retry for transient upstream failures (HTTP 429 / 503 / timeouts).

Cached answers never reach this layer: the agents look in ResponseCache first and only call the
model client on a miss, so the demo's recorded answers are never throttled.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from .llm import AiUpstreamError, ModelClient

log = logging.getLogger(__name__)


class AiRateLimitedError(RuntimeError):
    """A live model call was refused locally because a rate or concurrency limit was reached."""


class TokenBucket:
    """Thread-safe token bucket: `capacity` tokens, refilled at `capacity` per `period_s` seconds."""

    def __init__(
        self, capacity: int, period_s: float = 60.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        if capacity < 1 or period_s <= 0:
            raise ValueError("capacity must be >= 1 and period_s > 0")
        self._capacity = float(capacity)
        self._rate = capacity / period_s
        self._clock = clock
        self._tokens = float(capacity)
        self._updated = clock()
        self._lock = threading.Lock()

    def try_acquire(self) -> bool:
        with self._lock:
            now = self._clock()
            self._tokens = min(self._capacity, self._tokens + (now - self._updated) * self._rate)
            self._updated = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False


class RateLimiter:
    """Shared by every request in the process. Never blocks: over a limit it raises at once."""

    def __init__(
        self,
        requests_per_minute: int,
        max_concurrency: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        self._bucket = TokenBucket(requests_per_minute, 60.0, clock)
        self._slots = threading.BoundedSemaphore(max_concurrency)

    def acquire(self) -> None:
        if not self._slots.acquire(blocking=False):
            raise AiRateLimitedError("too many AI requests in progress")
        if not self._bucket.try_acquire():
            self._slots.release()
            raise AiRateLimitedError("AI request rate limit reached")

    def try_acquire_slot(self) -> bool:
        """Take only a concurrency slot (used by retries that already spent an RPM token)."""
        return self._slots.acquire(blocking=False)

    def release(self) -> None:
        self._slots.release()


class RateLimitedClient:
    """ModelClient wrapper: one RPM token per generate(), concurrency slot per attempt."""

    def __init__(
        self,
        inner: ModelClient,
        limiter: RateLimiter,
        *,
        retries: int = 2,
        backoff_s: float = 1.0,
        max_retry_s: float = 10.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._inner = inner
        self._limiter = limiter
        self._retries = retries
        self._backoff_s = backoff_s
        self._max_retry_s = max_retry_s
        self._sleep = sleep
        self._clock = clock

    def generate(self, *, agent: str, instruction: str, prompt: str, tools: list[Callable[..., Any]]) -> str:
        deadline = self._clock() + self._max_retry_s
        attempt = 0
        last_error: AiUpstreamError | None = None
        while True:
            if attempt == 0:
                self._limiter.acquire()
            elif not self._limiter.try_acquire_slot():
                assert last_error is not None
                raise last_error
            try:
                return self._inner.generate(agent=agent, instruction=instruction, prompt=prompt, tools=tools)
            except AiUpstreamError as exc:
                if not getattr(exc, "transient", False) or attempt >= self._retries:
                    raise
                last_error = exc
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise
                delay = min(self._backoff_s * (2**attempt), remaining)
                log.warning("transient AI upstream error, retrying in %.1fs", delay)
            finally:
                self._limiter.release()
            self._sleep(delay)
            attempt += 1
