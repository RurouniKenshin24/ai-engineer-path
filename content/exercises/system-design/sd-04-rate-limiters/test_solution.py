import math

import pytest
from solution import SlidingWindowLog, TokenBucket

# Every limiter here reads the time from a fake clock that the test sets by hand. The times and
# rates are chosen so that the arithmetic is exact in binary floating point (halves, quarters,
# eighths), so a correct limiter never misses by a rounding error.


class Clock:
    """A clock that shows whatever time the test sets, in seconds."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def burst(limiter, key: str, count: int, **kwargs) -> list[bool]:
    """Send count requests for key at the same instant; return what allow() answered."""
    return [limiter.allow(key, **kwargs) for _ in range(count)]


# TokenBucket


def test_a_new_key_starts_with_a_full_bucket():
    bucket = TokenBucket(rate=1, capacity=3, clock=Clock())
    assert burst(bucket, "a", 5) == [True, True, True, False, False], (
        "a key seen for the first time has capacity tokens: 3 requests at once, then no more"
    )


def test_a_key_first_seen_later_also_starts_full():
    clock = Clock(500.0)
    bucket = TokenBucket(rate=1, capacity=2, clock=clock)
    assert burst(bucket, "late", 3) == [True, True, False]


def test_tokens_come_back_at_the_rate():
    clock = Clock()
    bucket = TokenBucket(rate=2, capacity=4, clock=clock)
    assert burst(bucket, "a", 4) == [True] * 4
    clock.now = 0.5  # 0.5 s x 2 tokens a second = 1 token
    assert burst(bucket, "a", 2) == [True, False]
    clock.now = 1.5  # one more second: 2 more tokens
    assert burst(bucket, "a", 3) == [True, True, False]


def test_refill_is_continuous_so_fractions_of_a_token_add_up():
    clock = Clock()
    bucket = TokenBucket(rate=4, capacity=2, clock=clock)
    assert burst(bucket, "a", 2) == [True, True]
    clock.now = 0.125  # half a token: not enough for one request
    assert bucket.allow("a") is False
    clock.now = 0.25  # the half token from before plus another half
    assert bucket.allow("a") is True, (
        "refill is continuous: the half token earned by 0.125 s still counts at 0.25 s, even "
        "though a refused request came in between"
    )


def test_the_bucket_never_holds_more_than_its_capacity():
    clock = Clock()
    bucket = TokenBucket(rate=10, capacity=3, clock=clock)
    assert bucket.allow("a") is True
    clock.now = 100.0  # 1,000 tokens' worth of time, but the bucket holds 3
    assert burst(bucket, "a", 4) == [True, True, True, False], (
        "a long quiet spell fills the bucket to capacity and no further"
    )


def test_a_refused_request_takes_no_tokens():
    clock = Clock()
    bucket = TokenBucket(rate=1, capacity=2, clock=clock)
    assert burst(bucket, "a", 2) == [True, True]
    clock.now = 0.5
    assert bucket.allow("a") is False  # half a token
    clock.now = 1.0
    assert bucket.allow("a") is True, (
        "the refused request at 0.5 s took nothing, so by 1.0 s there is a whole token"
    )


def test_a_refused_cost_takes_none_of_the_tokens_there_are():
    clock = Clock()
    bucket = TokenBucket(rate=1, capacity=5, clock=clock)
    assert bucket.allow("a", cost=5) is True
    clock.now = 3.0  # 3 tokens
    assert bucket.allow("a", cost=4) is False
    assert bucket.allow("a", cost=3) is True, "refusing cost=4 left the 3 tokens in the bucket"


def test_cost_takes_that_many_tokens():
    bucket = TokenBucket(rate=1, capacity=10, clock=Clock())
    assert bucket.allow("a", cost=7) is True
    assert bucket.allow("a", cost=4) is False  # 3 left
    assert bucket.allow("a", cost=3) is True
    assert bucket.allow("a") is False


def test_cost_equal_to_capacity_is_allowed_from_a_full_bucket():
    bucket = TokenBucket(rate=1, capacity=5, clock=Clock())
    assert bucket.allow("a", cost=5) is True


def test_cost_above_capacity_is_always_refused_and_takes_nothing():
    clock = Clock()
    bucket = TokenBucket(rate=1, capacity=5, clock=clock)
    assert bucket.allow("a", cost=6) is False, "a full bucket of 5 can never pay for 6"
    clock.now = 1_000.0
    assert bucket.allow("a", cost=6) is False, "waiting doesn't help: the bucket stops at 5"
    assert bucket.allow("a", cost=5) is True, "the refused cost=6 took nothing"


def test_bucket_retry_after_is_zero_when_allowed_now():
    clock = Clock()
    bucket = TokenBucket(rate=2, capacity=3, clock=clock)
    assert bucket.retry_after("new") == 0
    assert bucket.retry_after("new", cost=3) == 0
    assert bucket.allow("a", cost=3) is True
    clock.now = 0.5  # exactly 1 token
    assert bucket.retry_after("a") == 0


def test_retry_after_is_the_wait_for_enough_tokens():
    clock = Clock()
    bucket = TokenBucket(rate=4, capacity=2, clock=clock)
    assert burst(bucket, "a", 2) == [True, True]
    assert bucket.retry_after("a") == pytest.approx(0.25), "1 token at 4 a second takes 0.25 s"
    assert bucket.retry_after("a", cost=2) == pytest.approx(0.5)
    clock.now = 0.125  # half a token so far
    assert bucket.retry_after("a") == pytest.approx(0.125)


def test_waiting_retry_after_is_enough():
    clock = Clock()
    bucket = TokenBucket(rate=4, capacity=2, clock=clock)
    assert burst(bucket, "a", 2) == [True, True]
    clock.now += bucket.retry_after("a", cost=2)
    assert bucket.allow("a", cost=2) is True


def test_retry_after_for_a_cost_above_capacity_is_infinite():
    bucket = TokenBucket(rate=1, capacity=5, clock=Clock())
    assert bucket.retry_after("a", cost=6) == math.inf, (
        "a cost above capacity is never allowed, so the wait is math.inf"
    )


def test_retry_after_takes_no_tokens():
    bucket = TokenBucket(rate=1, capacity=2, clock=Clock())
    for _ in range(5):
        bucket.retry_after("a")
    assert burst(bucket, "a", 3) == [True, True, False]


def test_keys_have_separate_buckets():
    clock = Clock()
    bucket = TokenBucket(rate=1, capacity=2, clock=clock)
    assert burst(bucket, "alice", 3) == [True, True, False]
    assert burst(bucket, "bob", 3) == [True, True, False], "alice's requests don't touch bob's"
    assert bucket.retry_after("carol") == 0
    clock.now = 1.0
    assert burst(bucket, "alice", 2) == [True, False]


def test_a_burst_then_the_steady_rate():
    clock = Clock()
    bucket = TokenBucket(rate=4, capacity=4, clock=clock)
    allowed = sum(burst(bucket, "a", 6))  # 6 at once: the 4 in the bucket get through
    for step in range(1, 17):  # then one request every 0.125 s, twice the rate, for 2 s
        clock.now = step * 0.125
        allowed += bucket.allow("a")
    # capacity + rate x time = 4 + 4 x 2 = 12
    assert allowed == 12, "a full bucket lets a burst of 4 through, then 4 a second"


@pytest.mark.parametrize("rate", [0, -1, math.inf, math.nan])
def test_a_rate_that_is_not_positive_and_finite_is_refused(rate):
    with pytest.raises(ValueError):
        TokenBucket(rate=rate, capacity=5, clock=Clock())


@pytest.mark.parametrize("capacity", [0, -2])
def test_a_capacity_below_one_is_refused(capacity):
    with pytest.raises(ValueError):
        TokenBucket(rate=1, capacity=capacity, clock=Clock())


@pytest.mark.parametrize("cost", [0, -1])
def test_a_cost_below_one_is_refused(cost):
    bucket = TokenBucket(rate=1, capacity=5, clock=Clock())
    with pytest.raises(ValueError):
        bucket.allow("a", cost=cost)
    with pytest.raises(ValueError):
        bucket.retry_after("a", cost=cost)


# SlidingWindowLog


def held(limiter, key: str) -> list[float]:
    """The timestamps the limiter's log holds for key; a key left out of the dict holds none."""
    return list(limiter.log.get(key, []))


def test_allows_up_to_the_limit_in_a_window():
    clock = Clock()
    limiter = SlidingWindowLog(limit=3, window=10, clock=clock)
    for now in (0, 1, 2):
        clock.now = now
        assert limiter.allow("a") is True
    clock.now = 3
    assert limiter.allow("a") is False, "3 requests in the last 10 s: the 4th is refused"


def test_requests_at_the_same_instant_count_one_each():
    limiter = SlidingWindowLog(limit=2, window=10, clock=Clock(5.0))
    assert burst(limiter, "a", 3) == [True, True, False]


def test_a_request_exactly_one_window_old_no_longer_counts():
    clock = Clock()
    limiter = SlidingWindowLog(limit=1, window=10, clock=clock)
    assert limiter.allow("a") is True
    clock.now = 9.5
    assert limiter.allow("a") is False, "the request at 0 is 9.5 s old: still in the window"
    clock.now = 10.0
    assert limiter.allow("a") is True, (
        "the window is (now - window, now]: a request exactly 10 s old has left it"
    )


def test_the_window_slides():
    clock = Clock()
    limiter = SlidingWindowLog(limit=2, window=10, clock=clock)
    for now, expected in [(0, True), (4, True), (6, False), (10, True), (11, False), (14, True)]:
        clock.now = now
        assert limiter.allow("a") is expected, f"at {now} s"


def test_refused_requests_are_not_counted():
    clock = Clock()
    limiter = SlidingWindowLog(limit=2, window=10, clock=clock)
    assert burst(limiter, "a", 2) == [True, True]  # both at 0
    for now in range(1, 10):
        clock.now = now
        assert limiter.allow("a") is False
    clock.now = 10
    assert burst(limiter, "a", 3) == [True, True, False], (
        "the 9 refused requests weren't logged, so at 10 s the window is empty again"
    )


def test_log_retry_after_is_zero_when_allowed_now():
    limiter = SlidingWindowLog(limit=2, window=10, clock=Clock())
    assert limiter.retry_after("a") == 0
    assert limiter.allow("a") is True
    assert limiter.retry_after("a") == 0, "one of two used: the next is allowed now"


def test_retry_after_waits_for_the_oldest_request_to_leave():
    clock = Clock()
    limiter = SlidingWindowLog(limit=2, window=10, clock=clock)
    assert limiter.allow("a") is True  # at 0
    clock.now = 4
    assert limiter.allow("a") is True
    clock.now = 6
    assert limiter.retry_after("a") == pytest.approx(4.0), "the request at 0 leaves at 10"
    clock.now += limiter.retry_after("a")
    assert limiter.allow("a") is True
    clock.now = 11
    assert limiter.retry_after("a") == pytest.approx(3.0), "now the request at 4 leaves at 14"


def test_retry_after_logs_nothing():
    limiter = SlidingWindowLog(limit=1, window=10, clock=Clock())
    for _ in range(5):
        limiter.retry_after("a")
    assert burst(limiter, "a", 2) == [True, False]


def test_the_log_holds_accepted_requests_oldest_first():
    clock = Clock()
    limiter = SlidingWindowLog(limit=3, window=10, clock=clock)
    for now in (0, 1, 1.5, 2):  # the request at 2 is refused
        clock.now = now
        limiter.allow("a")
    assert held(limiter, "a") == [0, 1, 1.5]


def test_allow_prunes_timestamps_that_no_longer_count():
    clock = Clock()
    limiter = SlidingWindowLog(limit=3, window=10, clock=clock)
    for now in (0, 1, 2):
        clock.now = now
        limiter.allow("a")
    clock.now = 20
    assert limiter.allow("a") is True
    assert held(limiter, "a") == [20], (
        "the requests at 0, 1 and 2 are over 10 s old: drop them, or the log grows forever"
    )


def test_retry_after_prunes_too():
    clock = Clock()
    limiter = SlidingWindowLog(limit=3, window=10, clock=clock)
    for now in (0, 5):
        clock.now = now
        limiter.allow("a")
    clock.now = 12
    assert limiter.retry_after("a") == 0
    assert held(limiter, "a") == [5], "at 12 s the request at 0 no longer counts"
    clock.now = 40
    limiter.retry_after("a")
    assert held(limiter, "a") == [], "an empty log, or the key left out of the dict"


def test_keys_have_separate_logs():
    limiter = SlidingWindowLog(limit=1, window=10, clock=Clock())
    assert limiter.allow("alice") is True
    assert limiter.allow("bob") is True, "alice's request doesn't count against bob"
    assert limiter.allow("alice") is False
    assert limiter.retry_after("carol") == 0


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_below_one_is_refused(limit):
    with pytest.raises(ValueError):
        SlidingWindowLog(limit=limit, window=10, clock=Clock())


@pytest.mark.parametrize("window", [0, -5, math.inf, math.nan])
def test_a_window_that_is_not_positive_and_finite_is_refused(window):
    with pytest.raises(ValueError):
        SlidingWindowLog(limit=3, window=window, clock=Clock())


# Both


def test_both_work_with_the_default_clock():
    bucket = TokenBucket(rate=1, capacity=1)
    assert bucket.allow("a") is True
    assert 0 < bucket.retry_after("a") <= 1, "the default clock counts real seconds"
    limiter = SlidingWindowLog(limit=1, window=60)
    assert limiter.allow("a") is True
    assert 0 < limiter.retry_after("a") <= 60
