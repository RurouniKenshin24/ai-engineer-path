import pytest
from solution import TransientError, retry


class Flaky:
    """A callable that raises the given errors, one per call, then returns "ok"."""

    def __init__(self, *errors: BaseException, log: list[str] | None = None) -> None:
        self.errors = list(errors)
        self.calls = 0
        self.log = [] if log is None else log

    def __call__(self) -> str:
        self.calls += 1
        self.log.append("call")
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


def test_first_success_returns_without_sleeping():
    func, sleeps = Flaky(), []
    assert retry(func, sleep=sleeps.append) == "ok"
    assert func.calls == 1
    assert sleeps == []


def test_retries_until_the_call_succeeds():
    func, sleeps = Flaky(TransientError("503"), TransientError("connection reset")), []
    assert retry(func, sleep=sleeps.append) == "ok"
    assert func.calls == 3
    assert sleeps == pytest.approx([0.1, 0.2])


def test_five_failures_back_off_then_reraise_the_last_error():
    errors = [TransientError(f"failure {n}") for n in range(1, 6)]
    func, sleeps = Flaky(*errors), []
    with pytest.raises(TransientError) as caught:
        retry(func, sleep=sleeps.append)
    assert caught.value is errors[-1]
    assert func.calls == 5
    assert sleeps == pytest.approx([0.1, 0.2, 0.4, 0.8])


def test_delays_are_capped_at_max_delay():
    func, sleeps = Flaky(*(TransientError() for _ in range(5))), []
    with pytest.raises(TransientError):
        retry(func, base_delay=0.25, max_delay=0.75, sleep=sleeps.append)
    assert sleeps == pytest.approx([0.25, 0.5, 0.75, 0.75])


def test_no_sleep_after_the_last_attempt():
    log: list[str] = []
    func = Flaky(*(TransientError() for _ in range(3)), log=log)
    with pytest.raises(TransientError):
        retry(func, attempts=3, sleep=lambda delay: log.append(f"sleep {delay:g}"))
    assert log == ["call", "sleep 0.1", "call", "sleep 0.2", "call"]

    log.clear()
    with pytest.raises(TransientError):
        retry(Flaky(TransientError(), log=log), attempts=1, sleep=lambda delay: log.append("sleep"))
    assert log == ["call"]


def test_non_retryable_error_raises_at_once_without_sleeping():
    declined = ValueError("card declined")
    func, sleeps = Flaky(declined, TransientError()), []
    with pytest.raises(ValueError) as caught:
        retry(func, sleep=sleeps.append)
    assert caught.value is declined
    assert func.calls == 1
    assert sleeps == []


def test_retry_on_chooses_which_errors_are_retried():
    func, sleeps = Flaky(ConnectionResetError(), TimeoutError()), []
    assert retry(func, retry_on=(ConnectionError, TimeoutError), sleep=sleeps.append) == "ok"
    assert sleeps == pytest.approx([0.1, 0.2])

    unlisted = TransientError("not in retry_on")
    sleeps.clear()
    with pytest.raises(TransientError) as caught:
        retry(Flaky(unlisted), retry_on=(ConnectionError,), sleep=sleeps.append)
    assert caught.value is unlisted
    assert sleeps == []


@pytest.mark.parametrize("attempts", [0, -1])
def test_attempts_below_one_raise_value_error(attempts):
    func, sleeps = Flaky(), []
    with pytest.raises(ValueError):
        retry(func, attempts=attempts, sleep=sleeps.append)
    assert func.calls == 0
    assert sleeps == []
