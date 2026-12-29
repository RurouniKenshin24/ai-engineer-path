import random

import pytest
from solution import APIError, IncompleteStreamError, call_with_retries, collect_stream

# No network and no real waiting: send() is a scripted fake, sleep records the waits, and the
# jitter comes from a fake or seeded random source.

OK = {"id": "resp-1", "text": "Your parcel left the depot."}


class Script:
    """A fake send(): raises the given errors one per call, then returns OK."""

    def __init__(self, *errors: BaseException, log: list[str] | None = None) -> None:
        self.errors = list(errors)
        self.calls = 0
        self.log = [] if log is None else log

    def __call__(self) -> dict:
        self.calls += 1
        self.log.append("send")
        if self.errors:
            raise self.errors.pop(0)
        return OK


class FixedRng:
    """A stand-in for random.Random whose draws are set in advance.

    random() returns the given fractions in turn, then keeps repeating the last one.
    """

    def __init__(self, *fractions: float) -> None:
        self.fractions = list(fractions)

    def random(self) -> float:
        if len(self.fractions) > 1:
            return self.fractions.pop(0)
        return self.fractions[0]

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.random()


def test_returns_the_first_success_without_waiting():
    send, waits = Script(), []
    result = call_with_retries(send, sleep=waits.append, rng=FixedRng(0.5))
    assert result is OK, "return exactly what send() returned"
    assert send.calls == 1
    assert waits == []


@pytest.mark.parametrize(
    "error",
    [
        APIError(408, "request timeout"),
        APIError(429, "rate limited"),
        APIError(500, "internal error"),
        APIError(502, "bad gateway"),
        APIError(503, "overloaded"),
        APIError(504, "gateway timeout"),
        APIError(529, "overloaded"),
        APIError(599, "network connect timeout"),
        TimeoutError("read timed out"),
        ConnectionResetError("connection reset by peer"),
        IncompleteStreamError("the stream ended early"),
    ],
    ids=repr,
)
def test_retries_rate_limits_server_errors_and_network_failures(error):
    send, waits = Script(error), []
    result = call_with_retries(send, base_delay=1.0, sleep=waits.append, rng=FixedRng(0.5))
    assert result is OK
    assert send.calls == 2, "a retryable error gets another call"
    assert waits == pytest.approx([0.5]), "the first retry waits rng.random() * base_delay"


@pytest.mark.parametrize(
    "error",
    [
        APIError(400, "bad request"),
        APIError(401, "invalid key"),
        APIError(403, "permission denied"),
        APIError(404, "no such model"),
        APIError(409, "conflict"),
        APIError(413, "request too large"),
        APIError(422, "unprocessable"),
        APIError(400, "prompt is too long", retry_after=1.0),
        ValueError("the reply is not JSON"),
        KeyError("choices"),
    ],
    ids=repr,
)
def test_raises_other_errors_at_once(error):
    send, waits = Script(error, APIError(503)), []
    with pytest.raises(type(error)) as caught:
        call_with_retries(send, sleep=waits.append, rng=FixedRng(0.5))
    assert caught.value is error, "raise the error itself, not a new or wrapped one"
    assert send.calls == 1, "a request that is wrong will fail the same way again"
    assert waits == []


def test_backoff_doubles_up_to_max_delay_with_full_jitter():
    # Caps for retries 1 to 6: 1, 2, 4, 8, then 16 and 32 capped at 10.
    send, waits = Script(*(APIError(503) for _ in range(6))), []
    rng = FixedRng(0.5, 0.25, 0.75, 0.5, 0.1, 0.9)
    result = call_with_retries(
        send, max_attempts=7, base_delay=1.0, max_delay=10.0, sleep=waits.append, rng=rng
    )
    assert result is OK
    assert waits == pytest.approx([0.5, 0.5, 3.0, 4.0, 1.0, 9.0])

    send, waits = Script(APIError(500)), []
    call_with_retries(send, base_delay=2.0, max_delay=1.0, sleep=waits.append, rng=FixedRng(0.5))
    assert waits == pytest.approx([0.5]), "max_delay caps even the first wait"


def test_retry_after_sets_the_wait_exactly():
    # The server's wait replaces the backoff: no jitter and no cap.
    send, waits = Script(APIError(429, "rate limited", retry_after=2.5)), []
    result = call_with_retries(send, max_delay=1.0, sleep=waits.append, rng=FixedRng(0.5))
    assert result is OK
    assert waits == [2.5]

    send, waits = Script(APIError(503, "overloaded", retry_after=0)), []
    call_with_retries(send, sleep=waits.append, rng=FixedRng(0.5))
    assert waits == [0], "retry_after=0 means retry at once; only None means it was not sent"

    # The retry count goes on while the server sets the wait: the third retry's cap is 4.
    errors = [APIError(500), APIError(429, retry_after=30.0), APIError(503)]
    send, waits = Script(*errors), []
    call_with_retries(
        send, max_attempts=4, base_delay=1.0, max_delay=8.0, sleep=waits.append, rng=FixedRng(0.5)
    )
    assert waits == pytest.approx([0.5, 30.0, 2.0])


def test_max_attempts_limits_the_calls_and_the_last_error_is_raised():
    log: list[str] = []
    errors = [APIError(503, "first"), TimeoutError("second"), APIError(529, "third")]
    send = Script(*errors, log=log)
    with pytest.raises(APIError) as caught:
        call_with_retries(
            send,
            max_attempts=3,
            base_delay=1.0,
            sleep=lambda seconds: log.append(f"sleep {seconds:g}"),
            rng=FixedRng(0.5),
        )
    assert caught.value is errors[-1], "raise the last error itself"
    assert log == ["send", "sleep 0.5", "send", "sleep 1", "send"], "no wait after the last call"

    log.clear()
    with pytest.raises(TimeoutError):
        call_with_retries(
            Script(TimeoutError(), log=log),
            max_attempts=1,
            sleep=lambda seconds: log.append("sleep"),
            rng=FixedRng(0.5),
        )
    assert log == ["send"]

    for max_attempts in (0, -2):
        send, waits = Script(), []
        with pytest.raises(ValueError):
            call_with_retries(
                send, max_attempts=max_attempts, sleep=waits.append, rng=FixedRng(0.5)
            )
        assert send.calls == 0, "check max_attempts before calling send"


def test_jitter_comes_from_the_rng_it_is_given():
    def waits_for(seed: int) -> list[float]:
        waits: list[float] = []
        send = Script(*(APIError(500) for _ in range(5)))
        call_with_retries(
            send,
            max_attempts=6,
            base_delay=1.0,
            max_delay=8.0,
            sleep=waits.append,
            rng=random.Random(seed),
        )
        return waits

    first = waits_for(7)
    assert first == waits_for(7), "the same seed must give the same waits"
    assert first != waits_for(8), "draw the jitter from rng, not from the random module"
    assert len(first) == 5
    for wait, cap in zip(first, [1, 2, 4, 8, 8], strict=True):
        assert 0 <= wait <= cap, f"a wait of {wait} is outside 0 to {cap}"

    send, waits = Script(APIError(500)), []
    assert call_with_retries(send, sleep=waits.append) is OK, "rng is optional"
    assert len(waits) == 1
    assert 0 <= waits[0] <= 0.5, "the defaults are base_delay=0.5 and max_delay=8.0"


def test_collect_stream_joins_text_and_keeps_the_latest_counts():
    events = [
        {"type": "usage", "input_tokens": 42, "output_tokens": 1},
        {"type": "ping"},
        {"type": "text", "text": "Your parcel"},
        {"type": "text", "text": ""},
        {"type": "status", "text": "not part of the reply"},
        {"type": "text", "text": " left the depot."},
        {"type": "usage", "output_tokens": 6},
        {"type": "stop", "reason": "end"},
        {"type": "usage", "output_tokens": 9},
    ]
    text, summary = collect_stream(iter(events))
    assert text == "Your parcel left the depot.", "join only the text events, in order"
    assert summary == {"input_tokens": 42, "output_tokens": 9, "stop_reason": "end"}, (
        "counts are running totals: keep the latest, don't add them up, read past the stop,"
        " and keep a count that a later usage event leaves out"
    )

    _, summary = collect_stream(
        [
            {"type": "usage", "output_tokens": 3},
            {"type": "usage", "input_tokens": 7},
            {"type": "stop", "reason": "end"},
        ]
    )
    assert summary == {"input_tokens": 7, "output_tokens": 3, "stop_reason": "end"}, (
        "a usage event that leaves out a count keeps the earlier value"
    )

    text, summary = collect_stream(
        [{"type": "text", "text": "Once upon"}, {"type": "stop", "reason": "max_tokens"}]
    )
    assert text == "Once upon"
    assert summary == {"input_tokens": 0, "output_tokens": 0, "stop_reason": "max_tokens"}


@pytest.mark.parametrize(
    "events",
    [
        [],
        [{"type": "text", "text": "Your parcel"}],
        [
            {"type": "usage", "input_tokens": 42, "output_tokens": 1},
            {"type": "text", "text": "Your parcel left"},
            {"type": "usage", "output_tokens": 4},
            {"type": "ping"},
        ],
    ],
    ids=["empty", "text-only", "no-stop"],
)
def test_collect_stream_raises_when_the_stream_is_cut_off(events):
    assert issubclass(IncompleteStreamError, ConnectionError), "keep the given class as it is"
    with pytest.raises(IncompleteStreamError):
        collect_stream(iter(events))


def test_collect_stream_raises_api_error_on_an_error_event():
    def events():
        yield {"type": "usage", "input_tokens": 42, "output_tokens": 1}
        yield {"type": "text", "text": "Your par"}
        yield {"type": "error", "status": 529, "message": "Overloaded"}
        raise AssertionError("collect_stream read on past the error event")

    with pytest.raises(APIError) as caught:
        collect_stream(events())
    assert caught.value.status == 529
    assert caught.value.message == "Overloaded"
    assert caught.value.retry_after is None
