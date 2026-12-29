"""Call back when the learner saves their solution.

The folder is watched, not the file, so editors that save by writing a temp file and
renaming it over the solution are still seen. A burst of saves counts once, when the file
has stopped changing for a short quiet time, and a save that leaves the content as it was
counts for nothing.

The quiet time is measured here: watchfiles collects changes in a set, so saving again
does not make it wait any longer.
"""

import hashlib
import logging
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import watchfiles
from watchfiles import Change

from aep.ai.redact import redact

_MAX_SETTLE_S = 2.0  # a file that never stops changing is run after this long
_JOIN_TIMEOUT_S = 2.0


@dataclass
class _Target:
    exercise_id: str
    path: Path
    seen: bytes | None = None  # sha256 of the content last seen


class SaveWatcher:
    """One daemon thread watching the solution of one exercise at a time.

    on_save runs on that thread. Whatever it or the watching raises goes to on_error,
    and an error from on_save does not end the watching.
    """

    def __init__(
        self,
        on_save: Callable[[str], None],
        *,
        debounce_ms: int = 300,
        watch_fn: Callable[..., Iterator[set[tuple[Change, str]]]] = watchfiles.watch,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        self._on_save = on_save
        self._debounce_ms = debounce_ms
        self._watch_fn = watch_fn
        self._on_error = on_error or _log_error
        self._current: _Target | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def watch(self, exercise_id: str, solution_file: Path) -> None:
        """Watch this solution; nothing restarts if it is the one already watched."""
        current = self._current
        if (
            self._thread is not None
            and self._thread.is_alive()
            and current is not None
            and (current.exercise_id, current.path) == (exercise_id, solution_file)
        ):
            return
        self.stop()
        target = self._target(exercise_id, solution_file)
        target.seen = _digest(solution_file)  # saving what is already there is no change
        self._stop = threading.Event()  # its own, so a thread still busy stays stopped
        self._thread = threading.Thread(
            target=self._run, args=(target, self._stop), name="save-watcher", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop watching. A thread busy in on_save is left to finish by itself."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(_JOIN_TIMEOUT_S)
            self._thread = None

    def handle_changes(self, changes: set[tuple[Change, str]]) -> bool:
        """Call on_save if these changes left new content in the solution file."""
        return self._current is not None and self._handle(self._current, changes)

    def _target(self, exercise_id: str, solution_file: Path) -> _Target:
        """Set what handle_changes looks for, without starting a thread."""
        self._current = _Target(exercise_id, solution_file)
        return self._current

    def _handle(
        self,
        target: _Target,
        changes: set[tuple[Change, str]],
        stop: threading.Event | None = None,
    ) -> bool:
        if not any(Path(path).name == target.path.name for _, path in changes):
            return False
        if not self._settle(target.path, stop or threading.Event()):
            return False
        digest = _digest(target.path)
        if digest is None or digest == target.seen:
            return False
        target.seen = digest
        self._on_save(target.exercise_id)
        return True

    def _settle(self, path: Path, stop: threading.Event) -> bool:
        """Wait until the file is left alone for the quiet time; False if told to stop."""
        deadline = time.monotonic() + _MAX_SETTLE_S
        last = _stamp(path)
        while not stop.wait(self._debounce_ms / 1000):
            now = _stamp(path)
            if now == last or time.monotonic() > deadline:
                return True
            last = now
        return False

    def _run(self, target: _Target, stop: threading.Event) -> None:
        try:
            for changes in self._watch_fn(
                target.path.parent,
                watch_filter=None,  # the file name check in _handle is the only filter
                stop_event=stop,
                recursive=False,
            ):
                if stop.is_set():
                    break
                try:
                    self._handle(target, changes, stop)
                except Exception as error:  # noqa: BLE001
                    self._on_error(error)
        except Exception as error:  # noqa: BLE001
            self._on_error(error)


def _stamp(path: Path) -> tuple[int, int, int] | None:
    """Changes whenever the file is written or replaced."""
    try:
        status = path.stat()
    except OSError:
        return None
    return status.st_mtime_ns, status.st_size, status.st_ino


def _digest(path: Path) -> bytes | None:
    """None when the file can't be read, as between an editor's delete and rename."""
    try:
        return hashlib.sha256(path.read_bytes()).digest()
    except OSError:
        return None


def _log_error(error: Exception) -> None:
    details = redact("".join(traceback.format_exception(error)))
    logging.getLogger(__name__).error("Watching for saves failed\n%s", details)
