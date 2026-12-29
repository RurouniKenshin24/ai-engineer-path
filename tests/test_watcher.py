import queue
import threading
import time
from pathlib import Path

import pytest
from watchfiles import Change

from aep.shell.watcher import SaveWatcher


def wait_for(condition, timeout: float = 30.0) -> None:
    """Poll until condition is true. The timeout is far longer than any run needs, so that a
    slow CI runner doesn't fail a test; a passing test returns as soon as it is true."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out waiting"
        time.sleep(0.02)


def solution(tmp_path: Path, text: str = "v1") -> Path:
    path = tmp_path / "solution.py"
    path.write_text(text)
    return path


class FakeWatch:
    """Stands in for watchfiles.watch: yields what the test puts in until told to stop."""

    def __init__(self) -> None:
        self.batches: queue.Queue = queue.Queue()
        self.calls: list[tuple[tuple, dict]] = []
        self.handled = 0  # batches the watcher has finished with
        self.ended = 0

    def __call__(self, *paths, stop_event, **options):
        self.calls.append((paths, options))
        try:
            while not stop_event.is_set():
                try:
                    batch = self.batches.get(timeout=0.01)
                except queue.Empty:
                    continue
                yield batch
                self.handled += 1  # asked for more, so this one is done
        finally:
            self.ended += 1


def modified(path: Path) -> set:
    return {(Change.modified, str(path))}


def test_other_files_are_ignored(tmp_path):
    calls = []
    f = solution(tmp_path)
    w = SaveWatcher(calls.append)
    w._target("py-99-demo", f)

    others = {
        (Change.added, str(tmp_path / "PROMPT.md")),
        (Change.modified, str(tmp_path / "solution.py.tmp")),
        (Change.modified, str(tmp_path / "solution.py~")),
    }

    assert w.handle_changes(others) is False and calls == []


def test_nothing_happens_without_a_target(tmp_path):
    calls = []
    assert SaveWatcher(calls.append).handle_changes(modified(solution(tmp_path))) is False
    assert calls == []


def test_atomic_rename_counts_as_one_save(tmp_path):
    calls = []
    f = solution(tmp_path)
    w = SaveWatcher(calls.append)
    w._target("py-99-demo", f)

    changes = {
        (Change.added, str(tmp_path / "solution.py.tmp")),
        (Change.deleted, str(f)),
        (Change.added, str(f)),
    }

    assert w.handle_changes(changes) is True and calls == ["py-99-demo"]


def test_unchanged_content_is_ignored(tmp_path):
    calls = []
    f = solution(tmp_path)
    w = SaveWatcher(calls.append)
    w._target("py-99-demo", f)

    assert w.handle_changes(modified(f)) is True
    assert w.handle_changes(modified(f)) is False
    f.write_text("v2")
    assert w.handle_changes(modified(f)) is True
    assert calls == ["py-99-demo", "py-99-demo"]


class SavesWhileWaiting:
    """Stands in for the stop event the watcher sleeps on: the next save lands during each
    quiet time, so the test doesn't depend on how fast the machine is."""

    def __init__(self, path: Path, texts: list[str]) -> None:
        self.path = path
        self.texts = texts
        self.waits: list[float] = []

    def wait(self, timeout: float) -> bool:
        self.waits.append(timeout)
        if self.texts:
            self.path.write_text(self.texts.pop(0))
        return False  # not told to stop


def test_saves_in_quick_succession_wait_for_the_file_to_settle(tmp_path):
    seen = []
    f = solution(tmp_path)
    w = SaveWatcher(lambda _: seen.append(f.read_text()), debounce_ms=150)
    target = w._target("py-99-demo", f)
    f.write_text("v2")
    # Each a different size: two writes can share a timestamp, but not the size too.
    saves = SavesWhileWaiting(f, ["v3.", "v4..", "v5..."])

    w._handle(target, modified(f), saves)  # the first save's event, with more on the way
    w.handle_changes(modified(f))  # the later saves' events: already covered

    assert seen == ["v5..."]
    assert saves.waits == [0.15] * 4  # three with a save in them, then a quiet one


def test_a_new_target_forgets_the_last_content(tmp_path):
    calls = []
    f = solution(tmp_path)
    w = SaveWatcher(calls.append)
    w._target("py-99-demo", f)
    w.handle_changes(modified(f))

    w._target("py-99-double", f)

    assert w.handle_changes(modified(f)) is True
    assert calls == ["py-99-demo", "py-99-double"]


def test_a_file_that_is_gone_is_not_a_save(tmp_path):
    calls = []
    w = SaveWatcher(calls.append)
    w._target("py-99-demo", tmp_path / "solution.py")

    assert w.handle_changes({(Change.deleted, str(tmp_path / "solution.py"))}) is False
    assert calls == []


def test_watching_looks_at_the_folder_and_skips_the_content_already_there(tmp_path):
    calls, fake = [], FakeWatch()
    f = solution(tmp_path)
    w = SaveWatcher(calls.append, watch_fn=fake)
    try:
        w.watch("py-99-demo", f)
        fake.batches.put(modified(f))  # saved without a change
        wait_for(lambda: fake.handled == 1)
        assert calls == []
        f.write_text("v2")
        fake.batches.put(modified(f))
        wait_for(lambda: calls)
    finally:
        w.stop()

    assert calls == ["py-99-demo"]
    [(paths, options)] = fake.calls
    assert paths == (tmp_path,)
    assert options["recursive"] is False and options["watch_filter"] is None


def watcher_threads(before: set[threading.Thread]) -> list[threading.Thread]:
    """The watchers' threads started since `before`. Counting every thread would fail when
    one left over from another test ends in the meantime."""
    return [t for t in threading.enumerate() if t.name == "save-watcher" and t not in before]


def test_retargeting_keeps_one_thread_and_stop_ends_it(tmp_path):
    fake = FakeWatch()
    first = solution(tmp_path)
    (tmp_path / "other").mkdir()
    second = solution(tmp_path / "other")
    before = set(threading.enumerate())
    w = SaveWatcher(lambda _: None, watch_fn=fake)

    w.watch("py-99-demo", first)
    wait_for(lambda: len(fake.calls) == 1)
    w.watch("py-99-demo", first)  # the same target: nothing restarts
    assert len(watcher_threads(before)) == 1 and len(fake.calls) == 1

    w.watch("py-99-double", second)
    wait_for(lambda: len(fake.calls) == 2)
    assert fake.ended == 1 and len(watcher_threads(before)) == 1

    w.stop()
    w.stop()  # harmless twice
    assert fake.ended == 2 and watcher_threads(before) == []


def test_an_error_in_on_save_is_reported_and_watching_goes_on(tmp_path):
    calls, errors, fake = [], [], FakeWatch()

    def on_save(exercise_id):
        calls.append(exercise_id)
        if len(calls) == 1:
            raise RuntimeError("boom")

    f = solution(tmp_path)
    w = SaveWatcher(on_save, watch_fn=fake, on_error=errors.append)
    try:
        w.watch("py-99-demo", f)
        for text in ("v2", "v3"):
            f.write_text(text)
            seen = len(calls)
            fake.batches.put(modified(f))
            wait_for(lambda seen=seen: len(calls) > seen)
    finally:
        w.stop()

    assert calls == ["py-99-demo", "py-99-demo"]
    assert [str(e) for e in errors] == ["boom"]


def test_an_error_from_watching_itself_is_reported(tmp_path):
    errors = []

    def broken(*paths, **options):
        raise OSError("no more watches")

    w = SaveWatcher(lambda _: None, watch_fn=broken, on_error=errors.append)
    try:
        w.watch("py-99-demo", solution(tmp_path))
        wait_for(lambda: errors)
    finally:
        w.stop()

    assert [str(e) for e in errors] == ["no more watches"]


def wait_until_listening(calls: list, path: Path) -> None:
    """Save until the watcher reports one, then forget those calls.

    watch() returns before the operating system is listening, and how long that takes
    varies, so a save made after a fixed pause can be missed.
    """
    deadline = time.monotonic() + 30
    attempt = 0
    while not calls:
        assert time.monotonic() < deadline, "the watcher never started listening"
        attempt += 1
        path.write_text(f"warm-up {attempt}")
        retry_at = time.monotonic() + 3  # longer than the debounce and the settling
        while not calls and time.monotonic() < retry_at:
            time.sleep(0.02)
    calls.clear()


@pytest.mark.slow
def test_real_watcher_fires_once_per_save(tmp_path):
    calls = []
    f = solution(tmp_path)
    w = SaveWatcher(calls.append)
    try:
        w.watch("py-99-demo", f)
        wait_until_listening(calls, f)
        f.write_text("v2")
        wait_for(lambda: calls)
        f.write_text("v2")
        time.sleep(1)  # nothing to wait for: a call here would be the failure
    finally:
        w.stop()

    assert calls == ["py-99-demo"]


@pytest.mark.slow
def test_real_watcher_runs_once_for_a_burst_of_saves(tmp_path):
    calls = []
    f = solution(tmp_path)
    # A quiet time far longer than the gap between the saves, so a slow machine that
    # stretches the gap still sees one burst.
    w = SaveWatcher(calls.append, debounce_ms=1000)
    try:
        w.watch("py-99-demo", f)
        wait_until_listening(calls, f)
        for text in ("v2", "v3"):  # as editors that rename a temp file over the target
            temp = tmp_path / "solution.py.tmp"
            temp.write_text(text)
            temp.replace(f)
            time.sleep(0.1)  # apart, so the watcher gets them as separate changes
        wait_for(lambda: calls)
        time.sleep(1.5)
    finally:
        w.stop()

    assert calls == ["py-99-demo"]
