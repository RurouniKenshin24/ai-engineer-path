import io
import re
import sqlite3
import threading

import pytest
from prompt_toolkit.application import Application, create_app_session
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.data_structures import Size
from prompt_toolkit.document import Document
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from prompt_toolkit.output.vt100 import Vt100_Output
from prompt_toolkit.shortcuts.choice_input import ChoiceInput
from prompt_toolkit.widgets import RadioList
from typer.testing import CliRunner

from aep import cli, services
from aep.cli import app
from aep.config import AppConfig
from aep.content import load_content, visible_content
from aep.errors import AEPError
from aep.paths import data_dir
from aep.services import check, open_exercise
from aep.shell import app as shell_app
from aep.shell import menu as menu_module
from aep.shell.app import SlashCompleter, run_shell, status_text
from aep.shell.commands import COMMANDS, Command, dispatch
from aep.shell.ui import ShellUI
from aep.workspace import solution_path

UP, DOWN = "\x1b[A", "\x1b[B"
CTRL_C, CTRL_D = "\x03", "\x04"


def completions(ctx, text: str) -> list[str]:
    found = SlashCompleter(ctx).get_completions(Document(text), CompleteEvent())
    return [completion.text for completion in found]


def shell(ctx, keys: str) -> None:
    with create_pipe_input() as inp:
        inp.send_text(keys)
        run_shell(ctx, input=inp, output=DummyOutput())


def test_status_text_shows_exercise_level_and_hint_state(ctx):
    open_exercise(ctx)
    assert "py-99-demo · easy · hints locked" in status_text(ctx)


def test_status_text_without_ai_or_an_exercise(ctx):
    assert status_text(ctx) == "AI not set up · no exercise open"


def test_status_text_shows_the_model_and_hint_use(ctx):
    ctx.config = AppConfig("anthropic", "claude-opus-5-5")
    open_exercise(ctx)
    solution_path(ctx.workspace_root, "py-99-demo").write_text("def add(a, b):\n    return 0\n")
    check(ctx)
    ctx.progress.record_help("py-99-demo", "hint1")

    assert status_text(ctx) == "claude-opus-5-5 · py-99-demo · easy · hint 1/3 used"


def test_completer_suggests_commands_and_ids(ctx):
    assert "/check" in completions(ctx, "/ch")
    assert "py-99-demo" in completions(ctx, "/check py")


def test_completer_lists_every_command_after_a_slash(ctx):
    names = completions(ctx, "/")
    assert "/next" in names and "/quit" in names and "/help" in names


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/next --track a", ["ai", "algorithms"]),
        ("/recall --track a", ["ai-engineering", "algorithms"]),
        ("/next --level ", ["easy", "medium", "hard"]),
        ("/next --id py-99-d", ["py-99-demo", "py-99-double"]),
        ("/solution py-99-do", ["py-99-double"]),
        ("/hint py-99-do", ["py-99-double"]),
        ("/learn py", ["python"]),
        ("/model o", ["openai", "openrouter"]),
        ("/stats x", []),
        ("hello", []),
        ("/check py-99-demo py", []),
    ],
)
def test_completer_suggests_option_values(ctx, text, expected):
    assert sorted(completions(ctx, text)) == sorted(expected)


@pytest.mark.parametrize(
    ("command", "shown", "drafted"),
    [
        ("next", ["python", "practical", "algorithms", "ai"], "system-design"),
        ("recall", ["python", "algorithms", "ai-engineering"], "system-design"),
    ],
)
def test_completer_leaves_out_a_hidden_courses_track(both_courses, command, shown, drafted):
    assert completions(both_courses, f"/{command} --track ") == [*shown, drafted]
    both_courses.content = visible_content(both_courses.content, show_drafts=False)
    assert completions(both_courses, f"/{command} --track ") == shown


def test_completer_suggests_course_topics(course_ctx):
    assert completions(course_ctx, "/course t") == ["t01-demo-topic"]


def test_completer_suggests_visible_courses(both_courses):
    assert completions(both_courses, "/course --course ") == ["alpha", "beta"]
    assert completions(both_courses, "/course 1 --course b") == ["beta"]
    both_courses.content = visible_content(both_courses.content, show_drafts=False)
    assert completions(both_courses, "/course --course ") == ["alpha"]


def test_shell_end_to_end_with_pipe_input(ctx):
    shell(ctx, "/stats\n/quit\n")

    text = ctx.ui.text
    assert "AI Engineer Path" in text  # the banner
    assert "Solved without AI" in text
    assert ctx.ui.output[-1].strip() == "Bye — see you tomorrow."


def test_the_shell_marks_its_context_so_services_word_reports_for_it(ctx):
    """/hint and /ask run a check whose report names /prep, not the CLI's."""
    assert ctx.shell is False
    shell(ctx, "/quit\n")
    assert ctx.shell is True


def test_the_shell_keeps_going_after_an_unexpected_error(ctx, monkeypatch):
    def broken(ctx, args, opts):
        raise OSError("disk full")

    monkeypatch.setitem(COMMANDS, "broken", Command("broken", "Fails.", "/broken", broken))

    shell(ctx, "/broken\n/stats\n/quit\n")

    assert "Something went wrong: OSError: disk full" in ctx.ui.text
    assert "Solved without AI" in ctx.ui.text
    assert ctx.ui.output[-1].strip() == "Bye — see you tomorrow."


def test_ctrl_c_clears_the_line_and_ctrl_d_exits(ctx):
    shell(ctx, f"/sta{CTRL_C}/next\n{CTRL_D}")

    assert "Unknown command" not in ctx.ui.text
    assert "[py-99-demo]" in ctx.ui.text
    assert ctx.ui.output[-1].strip() == "Bye — see you tomorrow."


def test_the_history_is_kept_in_the_data_folder(ctx):
    shell(ctx, "/stats\n/quit\n")
    assert "/stats" in (data_dir() / "history").read_text()


def test_shell_ui_chooses_with_the_arrow_keys():
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        inp.send_text(f"{DOWN}\r")
        assert ShellUI().choose("Pick one", ["[1, 2]", "[2]"]) == 1


def test_shell_ui_takes_the_default_choice_on_enter():
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        inp.send_text("\r")
        assert ShellUI().choose("Pick one", ["a", "b", "c"], default=2) == 2


def test_shell_ui_ctrl_c_interrupts_a_choice():
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        inp.send_text(CTRL_C)
        with pytest.raises(KeyboardInterrupt):
            ShellUI().choose("Pick one", ["a", "b"])


def screen_text(raw: str) -> list[str]:
    """What a VT100 terminal shows after `raw`: enough of one for a prompt_toolkit menu."""
    lines: list[list[str]] = [[]]
    row = col = 0
    for token in re.finditer(r"\x1b\[([?\d;]*)([a-zA-Z])|\x1b.|(.)", raw, re.DOTALL):
        args, command, char = token.groups()
        count = int(args) if args and args.isdigit() else 1
        if command == "A":
            row = max(0, row - count)
        elif command == "B":
            row += count
        elif command == "C":
            col += count
        elif command == "D":
            col = max(0, col - count)
        elif command in ("J", "K"):
            if command == "J":
                del lines[row + 1 :]
            if row < len(lines):
                del lines[row][col:]
        elif char == "\r":
            col = 0
        elif char == "\n":
            row += 1
        elif char == "\b":
            col = max(0, col - 1)
        elif char is not None:
            lines += [[] for _ in range(row + 1 - len(lines))]
            lines[row] += [" "] * (col + 1 - len(lines[row]))
            lines[row][col] = char
            col += 1
    return ["".join(line).rstrip() for line in lines]


def choose_on_screen(
    options: list[str], keys: str, *, columns: int = 80, **kwargs
) -> tuple[int, list[str]]:
    written = io.StringIO()
    output = Vt100_Output(written, lambda: Size(rows=40, columns=columns), enable_cpr=False)
    with create_pipe_input() as inp:
        inp.send_text(keys)
        with create_app_session(input=inp, output=output):
            picked = ShellUI().choose("Which one?", options, **kwargs)
    return picked, screen_text(written.getvalue())


LONG_CHOICE = (
    "Little or nothing: each entry expires first, and each write costs extra, "
    "as --ttl=5m and [1, 2] show"
)


@pytest.mark.parametrize(("keys", "picked"), [("2\r", 1), (f"{DOWN}\r", 1), ("\r", 0)])
def test_choose_wraps_a_long_choice_under_its_text(keys, picked):
    result, screen = choose_on_screen(["short", LONG_CHOICE, "after"], keys)

    assert result == picked
    start = next(i for i, line in enumerate(screen) if "Little or nothing" in line)
    first, second, after = screen[start : start + 3]
    indent = first.index("Little")
    assert second[:indent].isspace() and second[indent] != " "
    assert f"{first[indent:]} {second[indent:]}" == LONG_CHOICE  # whole, broken at a space
    assert after.index("after") == indent


@pytest.mark.parametrize("columns", [40, 57, 80, 120])
def test_choose_shows_every_choice_whole_at_any_width(columns):
    unbroken = "x" * 130
    options = [LONG_CHOICE, unbroken, "two\nlines"]

    result, screen = choose_on_screen(options, "\r", columns=columns, default=1)

    assert result == 1
    shown = "".join("".join(screen).split())
    for option in options:
        assert "".join(option.split()) in shown


def test_choose_still_answers_on_a_terminal_too_narrow_for_any_text():
    assert choose_on_screen([LONG_CHOICE, "b"], "2\r", columns=8)[0] == 1


def pick_by_keys(keys: str, *, count: int = 16, ui: ShellUI | None = None, **kwargs) -> int:
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        inp.send_text(keys)
        options = [f"choice {number}" for number in range(1, count + 1)]
        return (ui or ShellUI()).choose("Pick one", options, **kwargs)


@pytest.mark.parametrize(
    ("keys", "picked"),
    [
        ("10\r", 9),
        ("16\r", 15),
        ("17\r", 6),  # there is no 17, so the 7 starts over
        (f"1{DOWN}2\r", 1),  # any other key ends the number
        ("1j2\r", 1),
        (f"16{UP}\r", 14),  # the arrows carry on from the typed choice
    ],
)
def test_choose_reads_a_number_of_more_than_one_digit(keys, picked):
    assert pick_by_keys(keys) == picked


@pytest.mark.parametrize(("pause", "picked"), [(1.5, 1), (0.5, 11)])
def test_choose_starts_a_new_number_after_a_pause(pause, picked):
    times = iter([100.0, 100.0 + pause])

    assert pick_by_keys("12\r", ui=ShellUI(clock=lambda: next(times))) == picked


@pytest.mark.parametrize(
    ("keys", "default", "picked"),
    [
        ("2\r", None, 1),
        ("0\r", None, 0),
        ("0\r", 2, 2),
        ("7\r", None, 0),
        ("7\r", 1, 1),
        ("27\r", None, 1),  # a number that names no choice moves nothing
    ],
)
def test_choose_ignores_a_number_that_names_no_choice(keys, default, picked):
    assert pick_by_keys(keys, count=3, default=default) == picked


def test_the_menu_internals_that_number_keys_rely_on():
    """The path from choice()'s application to the menu, built but not run."""
    with create_app_session(output=DummyOutput()):
        options = [("a", "a"), ("b", "b")]
        menu_app = ChoiceInput(message="?", options=options, default="b")._create_application()

    menu = menu_app.layout.current_control.text.__self__
    assert isinstance(menu, RadioList)
    assert menu._selected_index == 1


def test_choose_raises_if_the_menu_cannot_be_moved(monkeypatch):
    def broken(app, index):
        raise AttributeError("no such menu")

    monkeypatch.setattr(menu_module, "_select", broken)

    with pytest.raises(AttributeError, match="no such menu"):
        pick_by_keys("2\r")


def test_shell_ui_asks_for_text_and_confirmation():
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        ui = ShellUI()
        inp.send_text("O(1)\r")
        assert ui.ask_text("Your answer") == "O(1)"
        inp.send_text("y\r")
        assert ui.confirm("Move on?") is True
        inp.send_text("\r")
        assert ui.confirm("Move on?") is False


def test_no_tty_prints_help():
    r = CliRunner().invoke(app, [])
    assert r.exit_code == 0 and "Usage" in r.output


def test_a_terminal_opens_the_shell(cli_env, monkeypatch):
    opened = []
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    monkeypatch.setattr(cli, "run_shell", opened.append)

    r = CliRunner().invoke(app, [])

    assert r.exit_code == 0, r.output
    [ctx] = opened
    assert isinstance(ctx.ui, ShellUI)
    with pytest.raises(sqlite3.ProgrammingError):  # closed once the shell ends
        ctx.progress.current_exercise()


class FakeWatcher:
    """Records what the shell asks of its SaveWatcher; nothing is watched."""

    def __init__(self, on_save, **options):
        self.on_save = on_save
        self.on_error = options["on_error"]
        self.targets: list[str] = []
        self.stopped = False

    def watch(self, exercise_id, solution_file):
        assert solution_file.parent.name == exercise_id
        if self.targets[-1:] != [exercise_id]:
            self.targets.append(exercise_id)

    def stop(self):
        self.stopped = True


@pytest.fixture
def watchers(monkeypatch):
    made: list[FakeWatcher] = []

    def make(on_save, **options):
        made.append(FakeWatcher(on_save, **options))
        return made[-1]

    monkeypatch.setattr(shell_app, "SaveWatcher", make)
    return made


def test_the_shell_watches_the_open_or_last_checked_exercise(ctx, watchers):
    open_exercise(ctx, exercise_id="py-99-double")  # its workspace, for /check ID
    ctx.ui.confirms = [True, True]
    open_exercise(ctx, exercise_id="py-99-demo")

    shell(ctx, "/check py-99-double\n/stats\n/next --id py-99-demo\n/check nope\n/quit\n")

    [watcher] = watchers
    # Already open at start-up, then the checked one, which /stats leaves; a failed /check too.
    assert watcher.targets == ["py-99-demo", "py-99-double", "py-99-demo"]
    assert watcher.stopped


def test_the_shell_watches_nothing_until_an_exercise_is_open(ctx, watchers):
    shell(ctx, f"/stats\n{CTRL_D}")

    assert watchers[0].targets == [] and watchers[0].stopped


def test_session_watches_the_exercise_it_opens(ctx, watchers):
    ctx.content.recall.clear()

    shell(ctx, "/session\n/quit\n")

    assert watchers[0].targets == [ctx.progress.current_exercise()]


def test_the_watcher_stops_when_the_shell_fails(ctx, watchers, monkeypatch):
    def fail(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(shell_app, "dispatch", fail)

    with pytest.raises(RuntimeError):
        shell(ctx, "/stats\n")
    assert watchers[0].stopped


def test_a_save_runs_the_tests_and_shows_the_report(ctx, watchers):
    open_exercise(ctx)
    shell(ctx, "/quit\n")
    ctx.ui.output.clear()
    # The shell has ended: a save that arrives this late runs nothing.
    watchers[0].on_save("py-99-demo")
    assert ctx.ui.output == []

    shell_app.check_saved(ctx, "py-99-demo")

    assert "● saved · running tests" in ctx.ui.output[0]
    assert "tests failing" in ctx.ui.output[1]


def test_a_save_after_the_prompt_has_closed_is_quiet(ctx, watchers, monkeypatch):
    open_exercise(ctx)
    shell(ctx, "/quit\n")

    def closed_loop(self):
        raise RuntimeError("Event loop is closed")

    monkeypatch.setattr(shell_app, "check_saved", lambda *args: None)
    monkeypatch.setattr(Application, "invalidate", closed_loop)

    watchers[0].on_save("py-99-demo")  # doesn't raise


@pytest.mark.parametrize(
    ("failure", "shown"),
    [
        (AEPError("No workspace."), "No workspace."),
        (OSError("disk full"), "Something went wrong: OSError: disk full"),
    ],
)
def test_a_failed_save_check_is_shown(ctx, monkeypatch, failure, shown):
    def fail(*args):
        raise failure

    monkeypatch.setattr(services, "check", fail)

    shell_app.check_saved(ctx, "py-99-demo")

    assert shown in ctx.ui.text


def test_a_failed_save_check_names_the_shells_commands(ctx, monkeypatch):
    def fail(*args):
        raise AEPError(
            "No workspace for py-99-demo yet. Run `practice next --id py-99-demo`.",
            hint="Run `practice setup`.",
        )

    monkeypatch.setattr(services, "check", fail)

    shell_app.check_saved(ctx, "py-99-demo")

    assert "Run `/next --id py-99-demo`." in ctx.ui.text
    assert "Run `practice setup`." in ctx.ui.text


def test_a_save_check_waits_for_a_typed_check_to_finish(ctx):
    open_exercise(ctx)
    thread = threading.Thread(target=shell_app.check_saved, args=(ctx, "py-99-demo"))
    with ctx.check_lock:  # held by /check while it runs and shows its report
        thread.start()
        thread.join(0.2)
        assert thread.is_alive() and ctx.ui.output == []
    thread.join(10)
    assert "tests failing" in ctx.ui.text


def test_typed_check_takes_the_check_lock(ctx, monkeypatch):
    open_exercise(ctx)
    held = []
    real = services.check

    def check_and_note(*args):
        held.append(ctx.check_lock.locked())
        return real(*args)

    monkeypatch.setattr(services, "check", check_and_note)

    dispatch(ctx, "/check")

    assert held == [True] and not ctx.check_lock.locked()


def test_an_open_exercise_of_a_hidden_course_is_not_watched(ctx, watchers, two_courses):
    ctx.content = load_content(two_courses)
    open_exercise(ctx, exercise_id="sd-99-cache")
    ctx.content = visible_content(ctx.content, show_drafts=False)

    shell(ctx, "/check\n/quit\n")

    assert watchers[0].targets == []
    assert "No exercise is open." in ctx.ui.text and "sd-99-cache" not in ctx.ui.text
