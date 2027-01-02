"""I-06: rate limiting, concurrency cap and transient backoff for live model calls. No network."""

import threading

import pytest

from cobolstudio.ai.config import AiConfig, load_config
from cobolstudio.ai.llm import AiUpstreamError, is_transient
from cobolstudio.ai.ratelimit import AiRateLimitedError, RateLimitedClient, RateLimiter, TokenBucket


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Scripted:
    """Fake ModelClient: each call pops the next reply; an exception is raised instead of returned."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.calls = 0

    def generate(self, *, agent, instruction, prompt, tools):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def _call(client) -> str:
    return client.generate(agent="a", instruction="i", prompt="p", tools=[])


def test_token_bucket_refills_over_time():
    clock = Clock()
    bucket = TokenBucket(2, 60.0, clock)
    assert bucket.try_acquire() and bucket.try_acquire()
    assert not bucket.try_acquire()
    clock.now = 29.0  # 2 per 60 s: one token after 30 s
    assert not bucket.try_acquire()
    clock.now = 30.0
    assert bucket.try_acquire()
    assert not bucket.try_acquire()
    clock.now = 1000.0  # never above capacity
    assert bucket.try_acquire() and bucket.try_acquire()
    assert not bucket.try_acquire()


def test_rate_limit_raises_without_calling_the_model():
    clock = Clock()
    inner = Scripted("one", "two")
    client = RateLimitedClient(inner, RateLimiter(1, 5, clock))
    assert _call(client) == "one"
    with pytest.raises(AiRateLimitedError):
        _call(client)
    assert inner.calls == 1
    clock.now = 60.0
    assert _call(client) == "two"


def test_concurrency_cap():
    limiter = RateLimiter(100, 1)
    started, finish = threading.Event(), threading.Event()

    class Slow:
        def generate(self, **_):
            started.set()
            finish.wait(5)
            return "ok"

    client = RateLimitedClient(Slow(), limiter)
    worker = threading.Thread(target=_call, args=(client,))
    worker.start()
    assert started.wait(5)
    with pytest.raises(AiRateLimitedError, match="in progress"):
        _call(RateLimitedClient(Scripted("x"), limiter))
    finish.set()
    worker.join(5)
    assert _call(RateLimitedClient(Scripted("x"), limiter)) == "x"  # slot released


def test_transient_errors_back_off_and_retry():
    sleeps: list[float] = []
    inner = Scripted(
        AiUpstreamError("ClientError", transient=True), AiUpstreamError("x", transient=True), "ok"
    )
    client = RateLimitedClient(inner, RateLimiter(10, 1), retries=2, backoff_s=0.5, sleep=sleeps.append)
    assert _call(client) == "ok"
    assert sleeps == [0.5, 1.0]


def test_permanent_errors_and_exhausted_retries_raise():
    client = RateLimitedClient(Scripted(AiUpstreamError("auth")), RateLimiter(10, 1), sleep=lambda _: None)
    with pytest.raises(AiUpstreamError):
        _call(client)
    errors = [AiUpstreamError("busy", transient=True) for _ in range(3)]
    inner = Scripted(*errors)
    client = RateLimitedClient(inner, RateLimiter(10, 1), retries=2, sleep=lambda _: None)
    with pytest.raises(AiUpstreamError):
        _call(client)
    assert inner.calls == 3


def test_is_transient():
    class ApiErr(Exception):
        def __init__(self, code):
            self.code = code

    assert is_transient(TimeoutError())
    assert is_transient(ApiErr(429)) and is_transient(ApiErr(503))
    assert not is_transient(ApiErr(401)) and not is_transient(ValueError())


def test_config_reads_limits_and_ignores_bad_values():
    config = load_config({"COBOLSTUDIO_AI_RPM": "30", "COBOLSTUDIO_AI_MAX_CONCURRENCY": "4"})
    assert (config.requests_per_minute, config.max_concurrency) == (30, 4)
    bad = load_config({"COBOLSTUDIO_AI_RPM": "lots", "COBOLSTUDIO_AI_MAX_CONCURRENCY": "0"})
    assert (bad.requests_per_minute, bad.max_concurrency) == (AiConfig().requests_per_minute, 2)


def test_retries_reuse_single_rpm_token():
    clock = Clock()
    sleeps: list[float] = []
    inner = Scripted(AiUpstreamError("429", transient=True), AiUpstreamError("503", transient=True), "ok")
    client = RateLimitedClient(
        inner, RateLimiter(1, 1, clock), retries=2, backoff_s=0.5, sleep=sleeps.append, clock=clock
    )
    assert _call(client) == "ok"
    assert inner.calls == 3
    assert sleeps == [0.5, 1.0]


def test_retry_raises_upstream_error_when_slots_busy():
    clock = Clock()
    limiter = RateLimiter(10, 1, clock)
    inner = Scripted(AiUpstreamError("503", transient=True), "never")

    def occupy(_delay: float) -> None:
        assert limiter.try_acquire_slot()

    client = RateLimitedClient(inner, limiter, retries=2, backoff_s=0.5, sleep=occupy, clock=clock)
    with pytest.raises(AiUpstreamError, match="503"):
        _call(client)
    limiter.release()
    assert inner.calls == 1


def test_retry_respects_max_retry_deadline():
    clock = Clock()
    sleeps: list[float] = []

    def advance(delay: float) -> None:
        sleeps.append(delay)
        clock.now += delay

    inner = Scripted(
        AiUpstreamError("503", transient=True),
        AiUpstreamError("503", transient=True),
        AiUpstreamError("503", transient=True),
    )
    client = RateLimitedClient(
        inner,
        RateLimiter(1, 1, clock),
        retries=3,
        backoff_s=1.0,
        max_retry_s=1.5,
        sleep=advance,
        clock=clock,
    )
    with pytest.raises(AiUpstreamError, match="503"):
        _call(client)
    assert sleeps == [1.0, 0.5]
    assert inner.calls == 3
