import time

import pytest
from solution import RateLimiter


class Clock:
    """A clock that shows whatever time the test sets."""

    def __init__(self, now: float = 500.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_a_burst_is_allowed_up_to_the_limit():
    limiter = RateLimiter(3, 10.0, Clock())
    assert [limiter.allow("a") for _ in range(5)] == [True, True, True, False, False]


def test_keys_have_separate_budgets():
    limiter = RateLimiter(1, 10.0, Clock())
    assert limiter.allow("a")
    assert limiter.allow("b")
    assert not limiter.allow("a")
    assert not limiter.allow("b")
    assert limiter.retry_after("c") == 0.0


def test_a_request_exactly_one_window_after_the_oldest_is_allowed():
    clock = Clock()
    limiter = RateLimiter(2, 10.0, clock)
    assert limiter.allow("a")
    clock.now += 4.0
    assert limiter.allow("a")
    clock.now += 5.75
    assert not limiter.allow("a")
    clock.now += 0.25  # 10 seconds after the first request
    assert limiter.allow("a")
    assert not limiter.allow("a")


def test_the_window_slides_instead_of_restarting():
    clock = Clock()
    limiter = RateLimiter(3, 8.0, clock)
    for _ in range(3):
        assert limiter.allow("a")
        clock.now += 3.0
    # Counted at 0, 3 and 6 seconds; it is now 9, so only the first has left the window.
    assert limiter.allow("a")
    assert not limiter.allow("a")


def test_retry_after_counts_down_to_the_oldest_request_leaving():
    clock = Clock()
    limiter = RateLimiter(2, 10.0, clock)
    assert limiter.retry_after("a") == 0.0
    limiter.allow("a")
    assert limiter.retry_after("a") == 0.0
    clock.now += 4.0
    limiter.allow("a")
    assert limiter.retry_after("a") == pytest.approx(6.0)
    clock.now += 2.5
    assert limiter.retry_after("a") == pytest.approx(3.5)
    clock.now += 3.5
    assert limiter.retry_after("a") == 0.0
    assert limiter.allow("a")
    assert limiter.retry_after("a") == pytest.approx(4.0)
    clock.now += 100.0
    assert limiter.retry_after("a") == 0.0


def test_retry_after_does_not_count_as_a_request():
    limiter = RateLimiter(2, 10.0, Clock())
    for _ in range(5):
        limiter.retry_after("a")
    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]


def test_rejected_requests_are_not_counted():
    clock = Clock()
    limiter = RateLimiter(2, 10.0, clock)
    limiter.allow("a")
    limiter.allow("a")
    for _ in range(9):
        clock.now += 1.0
        assert not limiter.allow("a")
    clock.now += 1.0
    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]


def test_100_000_calls_on_one_key_are_quick():
    clock = Clock()
    limiter = RateLimiter(1000, 1.0, clock)
    allowed = 0
    start = time.perf_counter()
    for _ in range(100):
        for _ in range(1000):
            clock.now += 1 / 2048  # 2048 requests arrive in each window
            allowed += limiter.allow("busy")
        elapsed = time.perf_counter() - start
        if elapsed > 0.6:
            break  # too slow already; don't run into the checker's timeout
    assert elapsed <= 0.6, (
        f"100,000 calls with a limit of 1,000 took over {elapsed:.2f}s (the limit is 0.6s)"
    )
    assert allowed == 49_000
