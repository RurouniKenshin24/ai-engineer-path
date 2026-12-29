"""The interactive shell: banner, prompt with slash-command completion, and status line.

It runs inline, not full screen: output scrolls like a normal terminal. Everything a
command shows goes through ctx.ui to sys.stdout, which patch_stdout redirects above the
prompt, so output from a background thread (the save watcher) never breaks the line
being typed.
"""

import threading
from collections.abc import Iterable, Iterator
from contextlib import suppress

from prompt_toolkit import PromptSession
from prompt_toolkit.application import get_app
from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.history import FileHistory
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.output import Output
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style

from aep import render, services
from aep.ai.redact import redact
from aep.app import AppContext
from aep.config import PROVIDERS, RUNTIME_LABELS
from aep.content import LEVELS
from aep.course import courses_with_topics
from aep.errors import AEPError
from aep.paths import data_dir
from aep.resources import all_topics
from aep.shell.commands import COMMANDS, Quit, dispatch, shell_error, show_check
from aep.shell.watcher import SaveWatcher
from aep.workspace import solution_path

# Commands whose first argument is an exercise id.
_ID_COMMANDS = ("check", "hint", "solution")

# Named colours, bold and dim only: no fixed backgrounds, so it reads on dark and light
# terminals alike. prompt_toolkit's defaults paint the menu light grey and reverse the
# toolbar.
_STYLE = Style.from_dict(
    {
        "prompt": "bold",
        "placeholder": "dim",
        "bottom-toolbar": "noreverse",
        "bottom-toolbar.text": "dim",
        "completion-menu": "bg:default fg:default",
        "completion-menu.completion": "bg:default fg:default",
        "completion-menu.completion.current": "bg:default noreverse bold ansicyan",
        "completion-menu.meta.completion": "bg:default fg:default dim",
        "completion-menu.meta.completion.current": "bg:default fg:default",
        "scrollbar.background": "bg:default",
        "scrollbar.button": "bg:default reverse",
    }
)

_KEYS = KeyBindings()


@_KEYS.add("c-c")
def _clear_line(event: KeyPressEvent) -> None:
    """Ctrl+C at the prompt clears the line in place."""
    event.current_buffer.reset()


def status_text(ctx: AppContext) -> str:
    """The model, then the open exercise, its level and hint state."""
    model = ctx.config.model if ctx.config is not None else "AI not set up"
    exercise_id = ctx.progress.current_exercise()
    exercise = ctx.content.exercises.get(exercise_id) if exercise_id else None
    if exercise is None:
        return f"{model} · no exercise open"
    hints = services.hint_state(ctx, exercise.id)
    return f"{model} · {exercise.id} · {exercise.meta.level} · {hints}"


class SlashCompleter(Completer):
    """Command names after "/", then exercise ids, tracks, levels, topics, courses, course
    topics and providers where they fit."""

    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx

    def get_completions(
        self, document: Document, complete_event: CompleteEvent
    ) -> Iterator[Completion]:
        text = document.text_before_cursor
        if not text.startswith("/"):
            return
        words = text.split()
        if len(words) == 1 and not text[-1].isspace():
            typed = text[1:].lower()
            for name, command in COMMANDS.items():
                if name.startswith(typed):
                    yield Completion(
                        f"/{name}", start_position=-len(text), display_meta=command.summary
                    )
            return
        word = "" if text[-1].isspace() else words[-1]
        previous = words[-1] if text[-1].isspace() else words[-2]
        for value, meta in self._values(words[0][1:].lower(), previous):
            if value.startswith(word):
                yield Completion(value, start_position=-len(word), display_meta=meta)

    def _values(self, command: str, previous: str) -> Iterable[tuple[str, str]]:
        """What can go after `previous` in this command, with a note to show beside it."""
        content = self._ctx.content
        exercises = [(e.id, e.meta.title) for e in content.exercises.values()]
        if previous == "--track":
            tracks = content.recall_tracks() if command == "recall" else content.exercise_tracks()
            return [(track, "") for track in tracks]
        if previous == "--level":
            return [(level, "") for level in LEVELS]
        if previous == "--id":
            return exercises
        if previous == "--course" and command == "course":
            return [(course.id, course.meta.title) for course in courses_with_topics(content)]
        if previous == f"/{command}":
            if command in _ID_COMMANDS:
                return exercises
            if command == "learn":
                return [(topic, "") for topic in all_topics(content.resources)]
            if command == "course":
                return [(topic.id, topic.meta.title) for topic in content.topics.values()]
            if command == "model":
                return [(name, RUNTIME_LABELS[name]) for name in PROVIDERS]
        return []


class _RedactedHistory(FileHistory):
    """Stores each line redacted, so a key pasted at the prompt never reaches the file."""

    def store_string(self, string: str) -> None:
        super().store_string(redact(string))


def run_shell(ctx: AppContext, *, input: Input | None = None, output: Output | None = None) -> None:
    """Read and run commands until /quit or Ctrl+D. The caller closes ctx.progress."""
    ctx.shell = True
    ctx.ui.show(render.banner(services.get_stats(ctx)))
    data_dir().mkdir(parents=True, exist_ok=True)
    session: PromptSession[str] = PromptSession(
        message="> ",
        completer=SlashCompleter(ctx),
        # Only for slash commands: while it may complete, prompt_toolkit keeps room for the
        # menu under the prompt, which would hold the status line away from it.
        complete_while_typing=Condition(_typing_a_command),
        bottom_toolbar=lambda: status_text(ctx),
        history=_RedactedHistory(data_dir() / "history"),
        placeholder=_placeholder,
        key_bindings=_KEYS,
        style=_STYLE,
        input=input,
        output=output,
    )
    stopping = threading.Event()

    def on_save(exercise_id: str) -> None:
        check_saved(ctx, exercise_id, stopping)
        # The status line may have changed. Safe from any thread, but it raises RuntimeError
        # if the prompt's event loop closed meanwhile, and then there is nothing to redraw.
        with suppress(RuntimeError):
            session.app.invalidate()

    watcher = SaveWatcher(on_save, on_error=lambda error: _show_error(ctx, error))
    with patch_stdout(raw=True):  # raw: Rich's colours pass through
        try:
            while True:
                _watch_saves(ctx, watcher)
                try:
                    line = session.prompt()
                except KeyboardInterrupt:  # a SIGINT from outside; Ctrl+C is bound to _clear_line
                    continue
                except EOFError:  # Ctrl+D
                    break
                try:
                    dispatch(ctx, line)
                except Quit:
                    break
        finally:
            watcher.stop()
            # A check still running finishes before the caller closes the progress store,
            # and no other starts.
            with ctx.check_lock:
                stopping.set()
    ctx.ui.show(render.goodbye())


def check_saved(ctx: AppContext, exercise_id: str, stopping: threading.Event | None = None) -> None:
    """Run the tests after a save and show the report. Errors are shown, never raised."""
    with ctx.check_lock:
        if stopping is not None and stopping.is_set():
            return
        try:
            ctx.ui.show(render.saved())
            show_check(ctx, services.check(ctx, exercise_id))
        except Exception as error:  # noqa: BLE001 - this runs on the watcher's thread
            _show_error(ctx, error)


def _watch_saves(ctx: AppContext, watcher: SaveWatcher) -> None:
    """Point the watcher at the exercise last opened or checked, else the current one."""
    try:
        exercise_id = ctx.watch_id or services.current_exercise_id(ctx)
        if exercise_id is None:
            return
        solution = solution_path(ctx.workspace_root, exercise_id)
        if solution.is_file():
            watcher.watch(exercise_id, solution)
    except Exception as error:  # noqa: BLE001 - outside dispatch, which catches the rest
        _show_error(ctx, error)


def _show_error(ctx: AppContext, error: Exception) -> None:
    if isinstance(error, AEPError):
        ctx.ui.show(shell_error(error))
    else:
        ctx.ui.show(render.unexpected_error(error))


def _typing_a_command() -> bool:
    return get_app().current_buffer.text.startswith("/")


def _placeholder() -> StyleAndTextTuples:
    if get_app().is_done:  # after Ctrl+D, leave a bare "> " in the scrollback
        return []
    text = "ask a question or type / for commands…" if "ask" in COMMANDS else "type / for commands…"
    return [("class:placeholder", text)]
