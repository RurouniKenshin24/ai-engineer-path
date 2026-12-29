import contextlib
import errno
import os
import random
import re
import socket
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from fakes import AnsweringUI, FakeProvider, FakeUI

from aep import checker, course, render, services
from aep.ai.base import AIError, Done, Usage
from aep.ai.capabilities import DEFAULT_MODELS
from aep.ai.tutor import LONG_REPLY_TOKENS, load_prompt
from aep.ai.usage import dollars
from aep.config import AppConfig
from aep.content import load_content, visible_content
from aep.errors import AEPError, Cancelled, LockedError, NotConfiguredError, NotFoundError
from aep.services import (
    ask,
    check,
    course_menu,
    course_stats,
    get_stats,
    hint,
    hint_state,
    open_exercise,
    read_topic,
    recall_round,
    reference_solution,
    resolve_exercise,
    run_course_test,
    run_session,
    run_topic_quiz,
    show_exercise,
    show_projects,
    show_stats,
    show_topic_pages,
    show_topics,
)
from aep.workspace import solution_path

SOLVED_ADD = "def add(a, b):\n    return a + b\n"


def write_solution(ctx, code, exercise_id=None):
    exercise_id = exercise_id or ctx.progress.current_exercise()
    solution_path(ctx.workspace_root, exercise_id).write_text(code)


def test_next_creates_workspace_and_sets_current(ctx):
    ex = open_exercise(ctx)
    assert ex.id == "py-99-demo"
    assert (ctx.workspace_root / "py-99-demo" / "solution.py").exists()
    assert ctx.progress.current_exercise() == "py-99-demo"
    assert ctx.progress.started_ids() == {"py-99-demo"}


def test_next_by_id_opens_that_exercise(ctx):
    assert open_exercise(ctx, exercise_id="py-99-double").id == "py-99-double"
    assert ctx.progress.current_exercise() == "py-99-double"


def test_next_returns_none_when_nothing_matches(ctx):
    assert open_exercise(ctx, level="hard") is None
    assert ctx.progress.current_exercise() is None


@pytest.mark.parametrize(
    ("option", "value"), [("track", "cooking"), ("track", "ai-engineering"), ("level", "extreme")]
)
def test_next_rejects_unknown_track_or_level(ctx, option, value):
    with pytest.raises(AEPError, match=f"Unknown {option} '{value}'"):
        open_exercise(ctx, **{option: value})


def test_next_track_ai_opens_an_ai_exercise(course_ctx):
    assert open_exercise(course_ctx, track="ai").id == "ai-99-demo"


def test_bare_next_never_picks_ai(course_ctx):
    assert open_exercise(course_ctx).id == "py-99-demo"
    write_solution(course_ctx, SOLVED_ADD)
    check(course_ctx)

    assert open_exercise(course_ctx) is None


SOLVED_AI = (
    "def shared_words(question, passage):\n"
    "    return len(set(question.casefold().split()) & set(passage.casefold().split()))\n"
)


def test_course_complete_ignores_ai_track(course_ctx):
    """The ai exercise is unsolved, and the last drill still finishes the drills."""
    open_exercise(course_ctx, exercise_id="py-99-demo")
    write_solution(course_ctx, SOLVED_ADD)
    outcome = check(course_ctx)
    assert outcome.course_complete and outcome.more_in_course  # the course's exercise is left


def test_finishing_the_drills_after_the_course_exercises_points_nowhere(course_ctx):
    open_exercise(course_ctx, track="ai")
    write_solution(course_ctx, SOLVED_AI)
    check(course_ctx)
    open_exercise(course_ctx, exercise_id="py-99-demo")
    write_solution(course_ctx, SOLVED_ADD)

    outcome = check(course_ctx)

    assert outcome.course_complete and not outcome.more_in_course


@pytest.mark.parametrize(("shell", "command"), [(True, "/course"), (False, "`practice course`")])
def test_a_session_with_every_drill_solved_points_to_the_course(course_ctx, shell, command):
    open_exercise(course_ctx, exercise_id="py-99-demo")
    write_solution(course_ctx, SOLVED_ADD)
    check(course_ctx)
    for question_id in course_ctx.content.recall:  # so the warm-up has nothing to ask
        course_ctx.progress.record_recall(question_id, True)
    course_ctx.shell = shell

    assert services.run_session(course_ctx) is None

    lines = course_ctx.ui.text.splitlines()
    assert lines[-2:] == [
        "You've solved every drill exercise. Nice work!",
        f"The courses have more: {command}",
    ]


def test_solving_an_ai_exercise_never_completes_the_drills(course_ctx):
    open_exercise(course_ctx, exercise_id="py-99-demo")
    write_solution(course_ctx, SOLVED_ADD)
    check(course_ctx)
    open_exercise(course_ctx, track="ai")
    write_solution(course_ctx, SOLVED_AI)

    outcome = check(course_ctx)

    assert outcome.record.newly_solved and not outcome.course_complete


def test_check_on_starter_fails_without_unlocking(ctx):
    open_exercise(ctx)
    out = check(ctx)
    assert out.result.status == "failed" and not out.record.newly_unlocked
    assert out.exercise.id == "py-99-demo"


def test_edit_then_fail_unlocks_then_solve_without_ai(ctx):
    open_exercise(ctx)
    write_solution(ctx, "def add(a, b):\n    return a - b\n")
    assert check(ctx).record.newly_unlocked
    write_solution(ctx, SOLVED_ADD)
    rec = check(ctx).record
    assert rec.newly_solved and rec.solved_without_ai


def test_check_with_nothing_open_raises_not_found(ctx):
    with pytest.raises(NotFoundError, match="No exercise is open") as info:
        check(ctx)
    assert info.value.hint == "Run `practice next`."


def test_unknown_exercise_id_is_named(ctx):
    with pytest.raises(NotFoundError, match="py-99-nope"):
        resolve_exercise(ctx, "py-99-nope")


def test_code_that_does_not_load_is_an_error(ctx):
    open_exercise(ctx)
    write_solution(ctx, "def add(a, b)\n    return a + b\n")
    out = check(ctx)
    assert out.result.status == "error"
    assert out.record.newly_unlocked


def test_solution_locked_until_solved(ctx):
    open_exercise(ctx)
    with pytest.raises(LockedError, match="The reference opens after you solve it"):
        reference_solution(ctx)
    write_solution(ctx, SOLVED_ADD)
    check(ctx)
    assert "return a + b" in reference_solution(ctx)


def test_solution_opens_after_the_walkthrough_hint(ctx):
    open_exercise(ctx)
    ctx.progress.record_help("py-99-demo", "hint1")
    ctx.progress.record_help("py-99-demo", "hint2")
    with pytest.raises(LockedError):
        reference_solution(ctx, "py-99-demo")
    ctx.progress.record_help("py-99-demo", "hint3")
    assert "return a + b" in reference_solution(ctx, "py-99-demo")


def test_leaving_unsolved_exercise_asks_first(ctx):
    open_exercise(ctx)
    ctx.ui = FakeUI(confirms=[False])

    assert open_exercise(ctx).id == "py-99-demo"

    assert ctx.ui.confirms == []  # the question was asked
    assert ctx.progress.current_exercise() == "py-99-demo"
    assert not (ctx.workspace_root / "py-99-double").exists()


def test_leaving_unsolved_exercise_when_confirmed_moves_on(ctx):
    open_exercise(ctx)
    ctx.ui = FakeUI(confirms=[True])

    assert open_exercise(ctx).id == "py-99-double"

    assert ctx.progress.current_exercise() == "py-99-double"
    assert (ctx.workspace_root / "py-99-double" / "solution.py").exists()


def test_solved_exercise_moves_on_without_asking(ctx):
    open_exercise(ctx)
    write_solution(ctx, SOLVED_ADD)
    check(ctx)

    # FakeUI() has no answers queued, so a question would fail the test.
    assert open_exercise(ctx).id == "py-99-double"


def test_reopening_keeps_the_learners_code(ctx):
    open_exercise(ctx)
    write_solution(ctx, SOLVED_ADD)
    open_exercise(ctx, exercise_id="py-99-demo")
    assert solution_path(ctx.workspace_root, "py-99-demo").read_text() == SOLVED_ADD


def test_show_exercise_shows_its_card(ctx, monkeypatch):
    monkeypatch.chdir(ctx.workspace_root.parent)
    exercise = open_exercise(ctx)

    show_exercise(ctx, exercise)

    assert "[py-99-demo] Add two numbers   (easy, ~5 min, no AI yet)" in ctx.ui.text
    assert "edit: workspace/py-99-demo/solution.py" in ctx.ui.text
    assert "hints locked" in ctx.ui.text


def test_hint_state(ctx):
    open_exercise(ctx)
    assert hint_state(ctx, "py-99-demo") == "hints locked"
    write_solution(ctx, "def add(a, b):\n    return 0\n")
    check(ctx)
    assert hint_state(ctx, "py-99-demo") == "hints unlocked"
    ctx.progress.record_help("py-99-demo", "hint1")
    ctx.progress.record_help("py-99-demo", "hint2")
    assert hint_state(ctx, "py-99-demo") == "hint 2/3 used"


def test_stats_count_solved_without_ai(ctx):
    open_exercise(ctx)
    write_solution(ctx, SOLVED_ADD)
    check(ctx)
    stats = get_stats(ctx)
    assert (stats.without_ai, stats.with_help, stats.streak) == (1, 0, 1)


# The names both network guards replace, in the app's process and in the check subprocess.
_SOCKET_METHODS = ("connect", "connect_ex", "sendto")  # of socket.socket
_SOCKET_FUNCTIONS = ("getaddrinfo", "gethostbyname", "gethostbyname_ex")  # of socket

# Python's ways out, each replaced by one that records the attempt and refuses it. The record
# catches an attempt whose error something swallowed.
_NETWORK_GUARD = """
import socket

def _guard(owner, name):
    def refuse(*args, **kwargs):
        with open({log!r}, "a", encoding="utf-8") as record:
            record.write(name + "\\n")
        raise OSError("network call: " + name)

    setattr(owner, name, refuse)

for _name in {methods!r}:
    _guard(socket.socket, _name)
for _name in {functions!r}:
    _guard(socket, _name)
"""


def guard_app_network(monkeypatch):
    """The same guard for this process: return the list of the calls it refused. The list
    catches a call whose error the app swallowed."""
    attempts = []

    def guard(owner, name):
        def refuse(*args, **kwargs):
            attempts.append(name)
            raise OSError("network call: " + name)

        monkeypatch.setattr(owner, name, refuse)

    for name in _SOCKET_METHODS:
        guard(socket.socket, name)
    for name in _SOCKET_FUNCTIONS:
        guard(socket, name)
    return attempts


@pytest.fixture
def check_network_log(tmp_path, monkeypatch):
    """Guard the pytest subprocess a learner check starts, and return the file that lists what
    it tried. Python imports sitecustomize from PYTHONPATH as it starts, before pytest and
    the learner's code."""
    log = tmp_path / "network.log"
    guard = tmp_path / "network-guard"
    guard.mkdir()
    source = _NETWORK_GUARD.format(
        log=str(log), methods=_SOCKET_METHODS, functions=_SOCKET_FUNCTIONS
    )
    (guard / "sitecustomize.py").write_text(source)
    real_env = checker._pytest_env
    monkeypatch.setattr(checker, "_pytest_env", lambda: real_env() | {"PYTHONPATH": str(guard)})
    return log


def test_drills_make_no_network_calls(ctx, monkeypatch, check_network_log):
    """A drill's own code opens no connection and looks up no name, neither in the app's
    process nor in the pytest subprocess that checks the solution.

    This is not a sandbox, and the app has none: learner code can reach the network when it
    is checked. The guard covers Python's socket module in the two processes (and in Python
    processes they start with the same environment). It would miss other programs, C
    extensions that open their own sockets, and code that goes round it through _socket.
    """

    attempts = guard_app_network(monkeypatch)
    open_exercise(ctx)
    write_solution(ctx, SOLVED_ADD)
    assert check(ctx).result.status == "passed"
    get_stats(ctx)
    assert attempts == []
    assert not check_network_log.exists()


def test_the_app_network_guard_records_a_call_that_is_swallowed(monkeypatch):
    attempts = guard_app_network(monkeypatch)
    names = [*_SOCKET_METHODS, *_SOCKET_FUNCTIONS]
    for name in names:
        owner = socket.socket if name in _SOCKET_METHODS else socket
        with contextlib.suppress(Exception):  # as app code that swallows errors would
            getattr(owner, name)(None, None)  # refused before the arguments are looked at
    assert attempts == names


def test_the_network_guard_reaches_the_check_subprocess(ctx, check_network_log):
    """Without this, the test above would pass even if the guard never loaded."""
    open_exercise(ctx)
    write_solution(
        ctx,
        "import socket\n\n\ndef add(a, b):\n"
        '    socket.create_connection(("127.0.0.1", 9), timeout=1)\n',
    )
    result = check(ctx).result
    assert result.status == "failed"
    assert "network call: getaddrinfo" in result.tests[0].message
    assert check_network_log.read_text().splitlines() == ["getaddrinfo"] * 2


# --- The course ------------------------------------------------------------------------------

TOPIC = "t01-demo-topic"
SECOND = "t02-second-topic"
PAGES = ["01-what-it-is.md", "02-scoring.md", "03-limits.md"]
# The demo topic has a design prompt, so its first page offers to write a design.
FIRST_PAGE = ["Next page", "Write a design", "Back to the course menu"]
MIDDLE_PAGE = ["Next page", "Previous page", "Back to the course menu"]
# Its last page offers to write one and to review it.
LAST_PAGE = [
    "Take the quiz",
    "Open the exercise",
    "See the project idea",
    "Write a design",
    "Review my design (needs AI)",
    "Previous page",
    "Back to the course menu",
]
# After the first choice (Start, Continue or Review): the menu's other three, then a way out.
MENU = ["Learn a topic", "Test your AI engineering skills", "Project ideas", "Leave the course"]
# Choices by their place in the lists above.
NEXT, PREVIOUS = 0, 1
TAKE_QUIZ = LAST_PAGE.index("Take the quiz")
OPEN_EXERCISE = LAST_PAGE.index("Open the exercise")
SEE_PROJECT = LAST_PAGE.index("See the project idea")
PREVIOUS_FROM_LAST = LAST_PAGE.index("Previous page")
LEARN_A_TOPIC = 1 + MENU.index("Learn a topic")
TEST_SKILLS = 1 + MENU.index("Test your AI engineering skills")
PROJECT_IDEAS = 1 + MENU.index("Project ideas")
LEAVE = 1 + MENU.index("Leave the course")
ALL_TOPICS, PICK_TOPICS = 0, 1
QUICK, FULL = 0, 1


def back_to_menu(page: list[str]) -> int:
    return page.index("Back to the course menu")


def choices_asked(ctx) -> list[list[str]]:
    return [options for kind, _, options in ctx.ui.asked if kind == "choose"]


def menus_asked(ctx) -> list[list[str]]:
    return [options for options in choices_asked(ctx) if options[1:] == MENU]


def pages_shown(ctx) -> list[str]:
    return re.findall(r"page (\d) of 3", ctx.ui.text)


def test_course_menu_offers_four_choices(course_ctx):
    course_ctx.ui = FakeUI(choices=[LEAVE])

    assert course_menu(course_ctx) is None

    four = ["Learn a topic", "Test your AI engineering skills", "Project ideas"]
    expected = ["Start: 1 · Demo topic", *four, "Leave the course"]
    assert course_ctx.ui.asked == [("choose", "AI engineering", expected)]
    assert course_ctx.ui.output == []  # leaving says nothing

    course_ctx.progress.mark_page_read(TOPIC, PAGES[0])
    course_ctx.ui = FakeUI(choices=[LEAVE])
    course_menu(course_ctx)
    assert choices_asked(course_ctx)[0][0] == "Continue: 1 · Demo topic (page 2 of 3)"


def test_project_ideas_return_to_the_menu(course_ctx):
    course_ctx.ui = FakeUI(choices=[PROJECT_IDEAS, LEAVE])

    assert course_menu(course_ctx) is None

    assert len(menus_asked(course_ctx)) == 2
    assert "Rank your own notes" in course_ctx.ui.text


def test_with_every_page_read_the_menu_offers_a_review(course_ctx):
    for page in PAGES:
        course_ctx.progress.mark_page_read(TOPIC, page)
    course_ctx.ui = FakeUI(choices=[0, back_to_menu(FIRST_PAGE), LEAVE])  # Review

    course_menu(course_ctx)

    assert choices_asked(course_ctx)[0][0] == "Review: 1 · Demo topic"
    assert pages_shown(course_ctx) == ["1"]


def test_continue_opens_first_unread_page(two_topics):
    ctx = two_topics
    for page in PAGES:
        ctx.progress.mark_page_read(TOPIC, page)
    ctx.progress.mark_page_read(SECOND, PAGES[0])
    ctx.ui = FakeUI(choices=[0, back_to_menu(MIDDLE_PAGE), LEAVE])  # Continue

    course_menu(ctx)

    menus = menus_asked(ctx)
    assert menus[0][0] == "Continue: 2 · Second topic (page 2 of 3)"
    assert "2 · Second topic · page 2 of 3" in ctx.ui.text
    assert pages_shown(ctx) == ["2"]
    assert ctx.course_position == (SECOND, 1)
    assert menus[1][0] == "Continue: 2 · Second topic (page 3 of 3)"


def test_continue_starts_at_the_first_unread_page_after_reading_ahead(two_topics):
    two_topics.progress.mark_page_read(SECOND, PAGES[0])
    two_topics.ui = FakeUI(choices=[LEAVE])

    course_menu(two_topics)

    assert choices_asked(two_topics)[0][0] == "Continue: 1 · Demo topic (page 1 of 3)"


def test_reader_marks_pages_read_and_navigates(course_ctx):
    pages = [NEXT, PREVIOUS, NEXT, NEXT, back_to_menu(LAST_PAGE)]
    course_ctx.ui = FakeUI(choices=[*pages, LEAVE])

    assert read_topic(course_ctx, "1") is None

    assert choices_asked(course_ctx)[:5] == [
        FIRST_PAGE,
        MIDDLE_PAGE,
        FIRST_PAGE,
        MIDDLE_PAGE,
        LAST_PAGE,
    ]
    assert pages_shown(course_ctx) == ["1", "2", "1", "2", "3"]
    text = course_ctx.ui.text
    assert "What ranking is" in text and "Where word counts fail" in text
    assert course_ctx.progress.pages_read() == {TOPIC: set(PAGES)}
    assert course_ctx.course_position == (TOPIC, 2)
    assert choices_asked(course_ctx)[5][1:] == MENU  # back at the menu


def test_reader_opens_a_topic_at_its_first_unread_page(course_ctx):
    course_ctx.progress.mark_page_read(TOPIC, PAGES[0])
    course_ctx.ui = FakeUI(choices=[back_to_menu(MIDDLE_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC)

    assert pages_shown(course_ctx) == ["2"]


def test_last_page_offers_quiz_exercise_project(course_ctx):
    course_ctx.ui = FakeUI(choices=[SEE_PROJECT, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    five = ["Take the quiz", "Open the exercise", "See the project idea", "Write a design"]
    five.append("Review my design (needs AI)")
    expected = [*five, "Previous page", "Back to the course menu"]
    assert choices_asked(course_ctx)[:2] == [expected, expected]  # asked again after it
    text = course_ctx.ui.text
    assert "Rank your own notes" in text
    assert "Write a script that ranks a folder of notes against a question." in text
    assert "ranking, text handling" in text and "Weigh rare words more" in text
    assert text.count("Where word counts fail") == 1  # the page itself isn't shown again


def test_previous_page_on_the_last_page(course_ctx):
    course_ctx.ui = FakeUI(choices=[PREVIOUS_FROM_LAST, back_to_menu(MIDDLE_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert pages_shown(course_ctx) == ["3", "2"]
    assert choices_asked(course_ctx)[:2] == [LAST_PAGE, MIDDLE_PAGE]
    assert course_ctx.course_position == (TOPIC, 1)


def test_open_exercise_uses_existing_flow(course_ctx):
    open_exercise(course_ctx, exercise_id="py-99-demo")
    course_ctx.ui = FakeUI(choices=[OPEN_EXERCISE], confirms=[True])  # leave py-99-demo

    exercise = read_topic(course_ctx, TOPIC, start=2)

    assert exercise is not None and exercise.id == "ai-99-demo"
    assert course_ctx.ui.asked[-1] == ("confirm", "Leave py-99-demo unsolved and move on?", None)
    assert course_ctx.progress.current_exercise() == "ai-99-demo"
    assert solution_path(course_ctx.workspace_root, "ai-99-demo").is_file()
    assert "[ai-99-demo] Count shared words" in course_ctx.ui.output[-1]
    assert "hints locked" in course_ctx.ui.output[-1]


def edit_topic(ctx, folder, **changes):
    """Change fields of a topic.yaml in ctx's content folder, then load the content again."""
    course_dir = ctx.content.topics[TOPIC].dir.parent
    root = course_dir.parent.parent
    path = course_dir / folder / "topic.yaml"
    meta = yaml.safe_load(path.read_text(encoding="utf-8"))
    meta.update(changes)
    path.write_text(yaml.safe_dump(meta, sort_keys=False), encoding="utf-8")
    ctx.content = load_content(root)


class OrderedUI(FakeUI):
    """A FakeUI that also puts each choose's question in the output, where it was asked."""

    def choose(self, question, options, *, default=None):
        self.output.append(f"<asked: {question}>")
        return super().choose(question, options, default=default)


def in_order(text: str, *parts: str) -> bool:
    """Whether each part is in text, each after the one before it."""
    position = 0
    for part in parts:
        position = text.find(part, position)
        if position == -1:
            return False
        position += len(part)
    return True


def test_first_page_shows_summary_prerequisites_and_prepare(two_topics):
    edit_topic(two_topics, "02-second-topic", prerequisites=[TOPIC])
    two_topics.ui = FakeUI(choices=[back_to_menu(FIRST_PAGE), LEAVE])

    read_topic(two_topics, SECOND)

    assert in_order(
        two_topics.ui.text,
        "2 · Second topic · page 1 of 3",
        "A small topic the tests can load.",
        "Before this: 1 · Demo topic",
        "To prepare:",
        "  The Python Tutorial   (course, free)",
        "    https://docs.python.org/3/tutorial/",
        "Sorting",
    )
    assert "Read more" not in two_topics.ui.text  # page 1 of 3 isn't the last


def test_middle_page_shows_no_topic_intro_or_read_more(course_ctx):
    course_ctx.ui = FakeUI(choices=[back_to_menu(MIDDLE_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=1)

    text = course_ctx.ui.text
    assert "1 · Demo topic · page 2 of 3" in text and "Scoring a passage" in text
    for absent in ("A small topic the tests can load.", "To prepare", "Read more", "https://"):
        assert absent not in text


def test_last_page_lists_read_more_before_its_choices(course_ctx):
    course_ctx.ui = OrderedUI(choices=[back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert in_order(
        course_ctx.ui.text,
        "1 · Demo topic · page 3 of 3",
        "Where word counts fail",
        "Read more:",
        "  Learn Data Structures and Algorithms in Python with Visualizations",
        "    https://youtu.be/ybe6EGe_wjo",
        "<asked: What next?>",
    )
    assert "To prepare" not in course_ctx.ui.text


def test_a_page_shown_again_shows_its_intro_again(course_ctx):
    course_ctx.ui = FakeUI(choices=[NEXT, PREVIOUS, back_to_menu(FIRST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC)

    assert course_ctx.ui.text.count("A small topic the tests can load.") == 2
    assert course_ctx.ui.text.count("To prepare:") == 2


def test_topic_without_prerequisites_or_resources_shows_only_the_summary(course_ctx):
    edit_topic(course_ctx, "01-demo-topic", prerequisites=[], prepare=[], resources=[])
    course_ctx.ui = FakeUI(choices=[NEXT, NEXT, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC)

    text = course_ctx.ui.text
    assert in_order(text, "page 1 of 3", "A small topic the tests can load.", "What ranking is")
    for absent in ("Before this", "To prepare", "Read more"):
        assert absent not in text


def test_unknown_prerequisite_or_resource_is_skipped(two_topics):
    # load_content doesn't check what ids point to: the validator does.
    edit_topic(
        two_topics,
        "02-second-topic",
        prerequisites=["t09-nowhere", TOPIC],
        prepare=["nope", "python-docs-tutorial"],
        resources=["gone"],
    )
    two_topics.ui = FakeUI(choices=[NEXT, NEXT, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(two_topics, SECOND)

    text = two_topics.ui.text
    assert "Before this: 1 · Demo topic\n" in text
    assert "To prepare:" in text and "The Python Tutorial" in text
    assert "nowhere" not in text and "nope" not in text and "gone" not in text
    assert "Read more" not in text  # none of its resources is there
    assert pages_shown(two_topics) == ["1", "2", "3"]


def test_learn_a_topic_lists_progress_and_opens_the_first_unread_page(two_topics):
    ctx = two_topics
    ctx.progress.mark_page_read(SECOND, PAGES[0])
    ctx.progress.record_recall("ai-r901", True)
    second_topic = 1
    ctx.ui = FakeUI(choices=[LEARN_A_TOPIC, second_topic, back_to_menu(MIDDLE_PAGE), LEAVE])

    course_menu(ctx)

    picker = ["Demo topic", "Second topic", "Back to the course menu"]
    assert ("choose", "Which topic?", picker) in ctx.ui.asked
    rows = [line.split() for line in ctx.ui.text.splitlines() if "topic" in line]
    assert ["1", "Demo", "topic", "0", "of", "3", "1", "of", "1", "not", "solved"] in rows
    assert ["2", "Second", "topic", "1", "of", "3", "–", "not", "solved"] in rows
    assert "2 · Second topic · page 2 of 3" in ctx.ui.text


def test_backing_out_of_the_topic_picker_reads_nothing(two_topics):
    back = 2  # after the two topics
    two_topics.ui = FakeUI(choices=[LEARN_A_TOPIC, back, LEAVE])

    assert course_menu(two_topics) is None

    assert len(menus_asked(two_topics)) == 2
    assert pages_shown(two_topics) == []
    assert two_topics.progress.pages_read() == {}
    assert two_topics.course_position is None


def test_the_course_without_topics_says_so(ctx):
    course_menu(ctx)
    read_topic(ctx, "1")
    show_projects(ctx)
    assert run_topic_quiz(ctx, "1") == []
    assert run_course_test(ctx, kind="quick") is None
    assert [shown.strip() for shown in ctx.ui.output] == ["No course has topics yet."] * 5
    assert ctx.ui.asked == []
    assert ctx.progress.course_tests() == []


# --- Topic quizzes ---------------------------------------------------------------------------

ANSWERS = {
    "ai-r901": "best match",
    "ai-r902": "shared words",
    "ai-r903": "nothing",
    "ai-r904": "once",
    "ai-r905": "casefold",
    "ai-r906": "&",
}
QUIZ_ORDER = ["ai-r901", "ai-r902", "ai-r905", "ai-r903", "ai-r904", "ai-r906"]  # easy to hard


def test_quiz_asks_every_topic_question_even_if_not_due(course_ctx):
    for question_id in ANSWERS:
        course_ctx.progress.record_recall(question_id, True)  # none is due before tomorrow
    course_ctx.config = AppConfig("fake", "fake-1")  # AI set up: a recall round would offer more
    course_ctx.ui = FakeUI(texts=[ANSWERS[q] for q in QUIZ_ORDER])

    answers = run_topic_quiz(course_ctx, "demo-topic")

    assert [a.question_id for a in answers] == QUIZ_ORDER
    assert all(a.correct for a in answers)
    assert [kind for kind, _, _ in course_ctx.ui.asked] == ["ask_text"] * 6  # no "ask the AI"
    assert "Which method makes a comparison ignore case?" in course_ctx.ui.text
    assert "Quiz: 6 of 6 correct" in course_ctx.ui.output[-1]


def test_quiz_records_cards(course_ctx):
    right = {"ai-r901", "ai-r905", "ai-r904"}
    course_ctx.ui = FakeUI(texts=[ANSWERS[q] if q in right else "no idea" for q in QUIZ_ORDER])

    answers = run_topic_quiz(course_ctx, "1")

    assert {a.question_id for a in answers if a.correct} == right
    cards = course_ctx.progress.recall_cards()
    assert set(cards) == set(ANSWERS)  # the course questions too: they now join the reviews
    assert {qid for qid, card in cards.items() if card.correct} == right
    assert all(card.seen == 1 for card in cards.values())
    assert "Quiz: 3 of 6 correct" in course_ctx.ui.text
    assert "✗ Not quite — answer: shared words" in course_ctx.ui.text


def test_retaking_a_quiz_the_same_day_moves_no_box(course_ctx):
    """Right answers to questions not yet due count, but don't push them out of the reviews."""
    right = {"ai-r901", "ai-r905", "ai-r904"}
    course_ctx.ui = FakeUI(texts=[ANSWERS[q] if q in right else "no idea" for q in QUIZ_ORDER])
    run_topic_quiz(course_ctx, "1")
    first = course_ctx.progress.recall_cards()
    course_ctx.ui = FakeUI(texts=[ANSWERS[q] for q in QUIZ_ORDER])

    run_topic_quiz(course_ctx, "1")

    again = course_ctx.progress.recall_cards()
    # Missed the first time, so due today: a right answer now moves it up as usual.
    for qid in set(ANSWERS) - right:
        assert (again[qid].box, again[qid].seen, again[qid].correct) == (2, 2, 1)
    # Right the first time, so not due until tomorrow: counted, but box and due stay.
    for qid in right:
        assert first[qid].box == 1
        assert again[qid] == replace(first[qid], seen=2, correct=2)
    statuses = course_stats(course_ctx, "demo").statuses
    assert statuses[TOPIC].quiz_correct == 6  # every last answer was right


def test_the_quiz_returns_to_the_last_page_choices(course_ctx):
    course_ctx.ui = FakeUI(
        texts=[ANSWERS[q] for q in QUIZ_ORDER],
        choices=[TAKE_QUIZ, back_to_menu(LAST_PAGE), LEAVE],
    )

    read_topic(course_ctx, TOPIC, start=2)

    assert choices_asked(course_ctx)[:2] == [LAST_PAGE, LAST_PAGE]
    assert course_ctx.ui.text.count("Where word counts fail") == 1  # the page isn't shown again
    assert "Quiz: 6 of 6 correct" in course_ctx.ui.text
    assert len(course_ctx.progress.recall_cards()) == 6


# --- The test of AI engineering skills -------------------------------------------------------

AFTER_TEST = ["Start: 2 · Second topic", "Start: 1 · Demo topic", "Back to the course menu"]


def answered(ctx) -> list[str]:
    """The ids of the questions asked, in order, found by the text of each."""
    by_text = {q.question: q.id for q in ctx.content.recall.values()}
    return [qid for shown in ctx.ui.output for text, qid in by_text.items() if text in shown]


STOP_LINE = (
    "Ctrl+C stops the test: your answers so far stay on your recall cards, but no score is kept."
)


def test_quick_test_asks_one_per_topic(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])  # back to the menu, leave

    result = run_course_test(ctx, kind="quick", rng=random.Random(1))

    asked = answered(ctx)
    assert [ctx.content.recall[qid].topic for qid in asked] == [TOPIC, SECOND]
    assert result.scores == {TOPIC: (1, 1), SECOND: (1, 1)}
    # Before the first question: how many there are, and how to stop.
    first_question = ctx.content.recall[asked[0]].question
    assert " ".join(ctx.ui.output[0].split()) == f"2 questions. {STOP_LINE}"
    assert first_question in ctx.ui.output[1]


def test_a_one_question_test_says_so(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    run_course_test(ctx, kind="quick", topic_refs=["2"], rng=random.Random(1))

    assert " ".join(ctx.ui.output[0].split()) == f"1 question. {STOP_LINE}"


@pytest.mark.parametrize("stop", [KeyboardInterrupt, Cancelled])
def test_ctrl_c_part_way_keeps_the_answers_but_saves_no_test(two_quizzed_topics, stop):
    """As the guide promises: the answers given stay on their cards, and no test is saved."""

    class StoppedAtTheSecondAnswer(AnsweringUI):
        def ask_text(self, prompt):
            if [kind for kind, _, _ in self.asked].count("ask_text") == 1:
                raise stop("Cancelled.")
            return super().ask_text(prompt)

    ctx = two_quizzed_topics
    ctx.ui = StoppedAtTheSecondAnswer(ctx.content.recall)

    with pytest.raises(stop):
        run_course_test(ctx, kind="full", rng=random.Random(2))

    first, second = answered(ctx)[:2]  # each question is shown before it is answered
    assert set(ctx.progress.recall_cards()) == {first}
    assert second not in ctx.progress.recall_cards()
    assert ctx.progress.course_tests() == []


def test_full_test_asks_three_per_topic(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.config = AppConfig("fake", "fake-1")  # AI set up: no "ask the AI" in a test all the same
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    result = run_course_test(ctx, kind="full", rng=random.Random(2))

    asked = answered(ctx)
    assert len(asked) == len(set(asked)) == 6
    assert [ctx.content.recall[qid].topic for qid in asked] == [TOPIC] * 3 + [SECOND] * 3
    assert {ctx.content.recall[qid].level for qid in asked[:3]} == {"easy", "medium", "hard"}
    assert result.scores == {TOPIC: (3, 3), SECOND: (3, 3)}
    assert ("confirm", "Ask the AI about this?", None) not in ctx.ui.asked


def test_test_asks_whether_or_not_questions_are_due(two_quizzed_topics):
    ctx = two_quizzed_topics
    for question_id in ctx.content.recall:
        ctx.progress.record_recall(question_id, True)  # none is due before tomorrow
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    result = run_course_test(ctx, kind="quick", topic_refs=["2"], rng=random.Random(3))

    assert result.scores == {SECOND: (1, 1)}


def test_test_scores_and_weakest(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, wrong={SECOND}, choices=[1, LEAVE])

    result = run_course_test(ctx, kind="full", rng=random.Random(4))

    assert result.scores == {TOPIC: (3, 3), SECOND: (0, 3)}
    assert result.weakest == [SECOND]  # a topic with every answer right is never called weak
    text = ctx.ui.text
    assert "Overall: 3 of 6 correct (50%)" in text
    assert "• 2 · Second topic (0 of 3)" in text and "• 1 · Demo topic" not in text


def test_test_is_recorded(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, wrong={TOPIC}, choices=[1, LEAVE])

    result = run_course_test(ctx, kind="quick", rng=random.Random(5))

    [record] = ctx.progress.course_tests()
    assert (record.id, record.kind, record.scores) == (result.test_id, "quick", result.scores)
    assert record.scores == {TOPIC: (0, 1), SECOND: (1, 1)}
    asked = answered(ctx)
    assert set(ctx.progress.recall_cards()) == set(asked)  # every answer is on its card too


def test_a_day_with_only_a_test_counts_for_the_streak(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    run_course_test(ctx, kind="quick", rng=random.Random(6))

    assert get_stats(ctx).streak == 1


def test_test_offers_weakest_lessons(two_quizzed_topics):
    ctx = two_quizzed_topics
    # Every answer on the second topic is missed, and the demo topic's one hard question,
    # which a full test always asks.
    ctx.ui = AnsweringUI(
        ctx.content.recall,
        wrong={SECOND},
        choices=[0, back_to_menu(FIRST_PAGE), LEAVE],  # Start: 2 · Second topic
    )
    ctx.ui.answers["Which set operator keeps the common words?"] = "wrong"

    result = run_course_test(ctx, kind="full", rng=random.Random(7))

    assert result.weakest == [SECOND, TOPIC]
    assert ("choose", "What next?", AFTER_TEST) in ctx.ui.asked
    assert "• 2 · Second topic (0 of 3)" in ctx.ui.text
    assert "• 1 · Demo topic (2 of 3)" in ctx.ui.text
    assert "2 · Second topic · page 1 of 3" in ctx.ui.text  # the lesson from its start
    assert choices_asked(ctx)[-1][1:] == MENU  # then back at the menu


def test_a_perfect_test_names_no_weak_topic(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    result = run_course_test(ctx, kind="quick", rng=random.Random(8))

    assert result.weakest == []
    assert "No weak topics in this test." in ctx.ui.text
    assert ("choose", "What next?", ["Back to the course menu"]) in ctx.ui.asked


def test_the_test_takes_topics_by_number_or_id(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    result = run_course_test(ctx, kind="full", topic_refs=["second-topic", "2"])

    assert result.scores == {SECOND: (3, 3)}
    with pytest.raises(NotFoundError, match="There is no course topic called 'nope'"):
        run_course_test(ctx, kind="quick", topic_refs=["1", "nope"])
    assert len(ctx.progress.course_tests()) == 1  # nothing was asked for the second


def test_the_menu_tests_every_topic(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[TEST_SKILLS, ALL_TOPICS, QUICK, 0, LEAVE])

    assert course_menu(ctx) is None

    which = ["All topics", "Pick topics", "Back to the course menu"]
    assert ("choose", "Test which topics?", which) in ctx.ui.asked
    kinds = ["Quick", "Full", "Back to the course menu"]
    assert ("choose", "Quick (1 question per topic) or full (3 per topic)?", kinds) in ctx.ui.asked
    [record] = ctx.progress.course_tests()
    assert (record.kind, record.scores) == ("quick", {TOPIC: (1, 1), SECOND: (1, 1)})
    assert len(menus_asked(ctx)) == 2  # back at the menu after the results


@pytest.mark.parametrize("before_back", [[], [ALL_TOPICS]])
def test_each_test_question_can_go_back_to_the_menu(two_quizzed_topics, before_back):
    ctx = two_quizzed_topics
    back = 2  # the last choice of "Test which topics?" and "Quick or full?"
    ctx.ui = FakeUI(choices=[TEST_SKILLS, *before_back, back, LEAVE])

    assert course_menu(ctx) is None

    assert len(menus_asked(ctx)) == 2
    assert ctx.ui.output == []  # nothing was asked or shown
    assert ctx.progress.course_tests() == []


def test_the_menu_tests_the_topics_picked(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(
        ctx.content.recall,
        choices=[TEST_SKILLS, PICK_TOPICS, FULL, 0, LEAVE],
        texts=["nope", " 2 , "],  # an unknown topic is asked again
    )

    course_menu(ctx)

    assert "There is no course topic called 'nope'." in ctx.ui.text
    [record] = ctx.progress.course_tests()
    assert (record.kind, record.scores) == ("full", {SECOND: (3, 3)})


def test_picking_no_topics_goes_back_to_the_menu(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[TEST_SKILLS, PICK_TOPICS, LEAVE], texts=[""])

    assert course_menu(ctx) is None

    assert ctx.progress.course_tests() == []
    assert len(menus_asked(ctx)) == 2


def test_recall_round_unchanged_after_refactor(make_ai_ctx, monkeypatch):
    """/recall asks, grades, records, explains and offers the AI through the shared step,
    exactly as before."""
    shared = []
    ask_and_record = services._ask_and_record

    def spy(ctx, question, *, offer_more):
        shared.append((question.id, offer_more))
        return ask_and_record(ctx, question, offer_more=offer_more)

    monkeypatch.setattr(services, "_ask_and_record", spy)
    # Yes to "ask the AI" for the first, then consent; no for the other two.
    ai_ctx = make_ai_ctx(
        ["Defaults are evaluated once."],
        choices=[0],
        texts=["[1,2]", "wrong"],
        confirms=[True, True, False, False],
    )

    answers = recall_round(ai_ctx, count=3)

    assert shared == [("py-r001", True), ("py-r002", True), ("py-r003", True)]
    assert [(a.question_id, a.correct, a.response) for a in answers] == [
        ("py-r001", True, "[1, 2]"),
        ("py-r002", True, "[1,2]"),
        ("py-r003", False, "wrong"),
    ]
    assert [(kind, prompt) for kind, prompt, _ in ai_ctx.ui.asked] == [
        ("choose", "Pick one"),
        ("confirm", "Ask the AI about this?"),
        ("confirm", ai_ctx.ui.asked[2][1]),  # consent
        ("ask_text", "Your answer"),
        ("confirm", "Ask the AI about this?"),
        ("ask_text", "Your answer"),
        ("confirm", "Ask the AI about this?"),
    ]
    assert ai_ctx.ui.asked[2][1].startswith("AI help sends what you ask about")
    text = ai_ctx.ui.text
    assert text.index("✓ Correct") < text.index("Defaults are evaluated once.")
    assert "✗ Not quite — answer: O(1)" in text and "See: The Python Tutorial" in text
    cards = ai_ctx.progress.recall_cards()
    assert {qid: card.correct for qid, card in cards.items()} == {
        "py-r001": 1,
        "py-r002": 1,
        "py-r003": 0,
    }
    assert ai_ctx.progress.help_events(None) == [("recall_ai", "py-r001")]


# --- course progress in stats, and what /ask knows of the course ------------------------------


def with_ai(ctx, replies=("A token is a piece of text.",)):
    """ctx with AI set up and a yes for consent; returns the provider, which keeps requests."""
    fake = FakeProvider(list(replies))
    ctx.config = AppConfig("fake", "fake-1")
    ctx.provider_factory = lambda cfg: fake
    ctx.ui = FakeUI(confirms=[True])
    return fake


def test_stats_shows_course_section_when_topics_exist(two_topics):
    ctx = two_topics
    first = ctx.content.topics["t01-demo-topic"]
    for page in first.pages:
        ctx.progress.mark_page_read(first.id, page.name)
    for question in course.quiz_questions(ctx.content.recall, first.id):
        ctx.progress.record_recall(question.id, True)
    scores = {first.id: (1, 1), "t02-second-topic": (0, 1)}
    ctx.progress.record_course_test("quick", scores, course="demo")

    stats = course_stats(ctx, "demo")
    show_stats(ctx)

    pages = sum(len(topic.pages) for topic in ctx.content.topics.values())
    assert (stats.topics_finished, stats.topics) == (1, 2)
    assert (stats.pages_read, stats.pages) == (len(first.pages), pages)
    assert list(stats.statuses) == ["t01-demo-topic", "t02-second-topic"]
    assert stats.last_test is not None and stats.last_test.kind == "quick"
    text = ctx.ui.text
    assert text.index("Solved without AI") < text.index("AI engineering course")
    assert f"Topics finished: 1 of 2   Pages read: {len(first.pages)} of {pages}" in text
    assert "(quick): 1 of 2 questions correct" in text
    rows = [line.split() for line in text.splitlines() if " topic " in line]
    assert rows[2:] == [  # after each topic's progress, the last test's score in each
        ["1", "Demo", "topic", "1", "of", "1"],
        ["2", "Second", "topic", "0", "of", "1"],
    ]


def retitle_courses(ctx, root, **titles):
    """Give the courses in root these titles, then load the content again."""
    for course_id, title in titles.items():
        path = root / "courses" / course_id / "course.yaml"
        meta = yaml.safe_load(path.read_text(encoding="utf-8"))
        path.write_text(yaml.safe_dump({**meta, "title": title}), encoding="utf-8")
    ctx.content = visible_content(load_content(root), show_drafts=True)


def course_sections(text: str) -> dict[str, str]:
    """Each course section of /stats, by its heading, in the order shown."""
    parts = re.split(r"^(.+ course)\n", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


@pytest.mark.parametrize("progress", ["page", "card", "test"])
def test_stats_shows_each_course_with_progress(both_courses, two_courses, progress):
    ctx = both_courses
    retitle_courses(ctx, two_courses, alpha="Gardening", beta="Cooking")
    # One kind of progress, in the second course only.
    if progress == "page":
        ctx.progress.mark_page_read("s01-caching", "01-what-a-cache-is.md")
    elif progress == "card":
        question = next(q for q in ctx.content.recall.values() if q.topic == "s01-caching")
        ctx.progress.record_recall(question.id, False)
    else:
        ctx.progress.record_course_test("quick", {"s01-caching": (1, 1)}, course="beta")

    show_stats(ctx)

    assert list(course_sections(ctx.ui.text)) == ["Cooking course"]

    # Progress in both: both, in course order, each with its own topics and latest test.
    ctx.progress.record_course_test("full", {"t01-alpha-basics": (2, 3)}, course="alpha")
    ctx.progress.record_course_test("quick", {"s01-caching": (0, 1)}, course="beta")
    ctx.ui = FakeUI()

    show_stats(ctx)

    sections = course_sections(ctx.ui.text)
    assert list(sections) == ["Gardening course", "Cooking course"]
    gardening, cooking = sections.values()
    assert "(full): 2 of 3 questions correct" in gardening
    assert "Alpha basics" in gardening and "Caching" not in gardening
    assert "Topics finished: 0 of 1" in gardening
    assert "(quick): 0 of 1 question correct" in cooking
    assert "Caching" in cooking and "Alpha basics" not in cooking
    assert "Building blocks" in cooking and "Building blocks" not in gardening
    assert list(course_stats(ctx, "alpha").statuses) == ["t01-alpha-basics"]
    assert course_stats(ctx, "alpha").last_test.course == "alpha"
    assert course_stats(ctx, "beta").last_test.course == "beta"


def test_stats_for_a_new_learner_shows_first_course(both_courses, two_courses):
    ctx = both_courses
    retitle_courses(ctx, two_courses, alpha="Gardening", beta="Cooking")

    show_stats(ctx)

    sections = course_sections(ctx.ui.text)
    assert list(sections) == ["Gardening course"]
    assert "Last test: none yet" in sections["Gardening course"]


def test_stats_without_topics_is_unchanged(ctx):
    ctx.progress.record_recall("py-r001", True)

    show_stats(ctx)

    alone = FakeUI()
    alone.show(render.stats_table(get_stats(ctx)))
    assert ctx.ui.text == alone.text


def test_stats_counts_ai_exercises_with_the_other_tracks(course_ctx):
    open_exercise(course_ctx, exercise_id="ai-99-demo")
    reference = course_ctx.content.exercises["ai-99-demo"].reference_path.read_text()
    write_solution(course_ctx, reference)
    check(course_ctx)
    course_ctx.ui = FakeUI()

    show_stats(course_ctx)

    assert "Solved without AI: 1   With help: 0" in course_ctx.ui.text
    assert ["ai", "1", "0"] in [
        [words[0], *words[2:]]
        for words in map(str.split, course_ctx.ui.text.splitlines())
        if words[:1] == ["ai"]
    ]


def test_ask_names_current_topic_and_page(course_ctx):
    fake = with_ai(course_ctx)
    topic = course_ctx.content.topics["t01-demo-topic"]
    course_ctx.course_position = (topic.id, 1)

    ask(course_ctx, "why?")

    [request] = fake.requests
    assert request.messages[-1].text == (
        "COURSE PAGE\n"
        f'The learner last read the course topic "{topic.meta.title}", '
        f'page "{topic.page_title(1)}".\n\n'
        "QUESTION\nwhy?"
    )
    lesson = topic.pages[1].read_text(encoding="utf-8").splitlines()[1:]
    sent = request.system + request.messages[-1].text
    assert not any(line in sent for line in lesson if len(line) > 20)


def test_ask_without_position_is_unchanged(course_ctx):
    fake = with_ai(course_ctx)

    ask(course_ctx, "why?")

    assert fake.requests[0].messages[-1].text == "why?"


# --- The design review -------------------------------------------------------------------------

DESIGN = "dp-01-notes-search"
TEMPLATE = (
    "# Design: dp-01-notes-search\n"
    "\n"
    "Design a search over one person's notes.\n"
    "\n"
    "## Says how notes are split\n"
    "\n"
    "## Says how results are ranked\n"
    "\n"
    "## Says how quality is measured\n"
    "\n"
)
WRITTEN = "# Notes search\n\nSplit each note at its headings. Rank by shared words.\n"
REVIEW = "1. Says how notes are split: met. It splits at headings."
CHAT = {
    "id": "dp-01-chat-memory",
    "prompt": (
        "Design the memory for a chat assistant that remembers what one person told it "
        "across many sessions, months apart."
    ),
    "checklist": ["Says what is kept", "Says what is forgotten", "Says how it is tested"],
}
CHAT_LABEL = "Design the memory for a chat assistant that remembers what…"
NOTES_LABEL = "Design a search over one person's notes."
WRITE_DESIGN = LAST_PAGE.index("Write a design")
REVIEW_DESIGN = LAST_PAGE.index("Review my design (needs AI)")
NO_USAGE = "Your provider didn't say what this review used, so there's no cost estimate."
METERED = Usage(300_000, 70_000)  # enough that the cost shows in cents at any list price


def design_path(ctx, prompt_id=DESIGN):
    return ctx.workspace_root / "designs" / f"{prompt_id}.md"


def old_design_path(ctx, prompt_id=DESIGN):
    """Where design files were before the designs folder."""
    return ctx.workspace_root / "course" / "system-design" / f"{prompt_id}.md"


def write_design(ctx, text=WRITTEN, prompt_id=DESIGN):
    path = design_path(ctx, prompt_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def shown_path(path) -> str:
    return str(path.resolve())  # as render shows a path outside the current folder


def failing_on(monkeypatch, method, path, error):
    """Make Path.<method> raise error for `path` only (other files still work)."""
    original = getattr(Path, method)

    def patched(self, *args, **kwargs):
        if self == path:
            raise error
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, patched)


def denied() -> PermissionError:
    return PermissionError(errno.EACCES, os.strerror(errno.EACCES))


class MeteredReview(FakeProvider):
    """Bills each reply as a request of METERED to the default Claude model."""

    model = DEFAULT_MODELS["anthropic"]

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done):
                event = Done(replace(event.response, usage=METERED))
            yield event


def metered_ctx(ctx, replies):
    """ctx with AI set up as the default Claude model, billing METERED a reply, and a yes for
    consent."""
    fake = MeteredReview(replies)
    ctx.config = AppConfig("anthropic", fake.model)
    ctx.provider_factory = lambda cfg: fake
    ctx.ui = FakeUI(confirms=[True])
    return fake


def test_new_design_files_go_to_designs_folder(course_ctx):
    course_ctx.ui = FakeUI(choices=[WRITE_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    path = course_ctx.workspace_root / "designs" / f"{DESIGN}.md"
    assert path.read_text(encoding="utf-8") == TEMPLATE
    assert f"Your design file is ready: {shown_path(path)}" in course_ctx.ui.text
    assert not (course_ctx.workspace_root / "course").exists()

    # With a file in both places, the one in the designs folder is used.
    old = old_design_path(course_ctx)
    old.parent.mkdir(parents=True)
    old.write_text("# Old notes\n", encoding="utf-8")
    path.write_text(WRITTEN, encoding="utf-8")
    fake = with_ai(course_ctx, [REVIEW])

    services.review_design(course_ctx, DESIGN)

    [request] = fake.requests
    assert "Split each note" in request.messages[0].text
    assert "Old notes" not in request.messages[0].text


def test_design_file_at_old_path_is_kept_and_reviewed(course_ctx):
    old = old_design_path(course_ctx)
    old.parent.mkdir(parents=True)
    old.write_text(WRITTEN, encoding="utf-8")
    # Written from the first page and from the last.
    first = [FIRST_PAGE.index("Write a design"), 0, back_to_menu(FIRST_PAGE), LEAVE]
    for start, choices in ((0, first), (2, [WRITE_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])):
        course_ctx.ui = FakeUI(choices=choices)

        read_topic(course_ctx, TOPIC, start=start)

        assert f"Your design file: {shown_path(old)}" in course_ctx.ui.text
    fake = with_ai(course_ctx, [REVIEW])
    course_ctx.ui = FakeUI(
        confirms=[True], choices=[REVIEW_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE]
    )

    read_topic(course_ctx, TOPIC, start=2)

    assert ("choose", "Review which design?", [NOTES_LABEL, "Back"]) in course_ctx.ui.asked
    [request] = fake.requests
    assert "Split each note at its headings" in request.messages[0].text
    assert old.read_text(encoding="utf-8") == WRITTEN
    assert not design_path(course_ctx).exists()


@pytest.mark.parametrize("every", [True, False])
def test_the_folder_named_is_the_old_one_only_when_every_design_is_there(course_ctx, every):
    notes = course_ctx.content.topics[TOPIC].meta.design_prompts[0].model_dump()
    edit_topic(course_ctx, "01-demo-topic", design_prompts=[notes, CHAT])
    old = old_design_path(course_ctx)
    old.parent.mkdir(parents=True)
    old.write_text(TEMPLATE, encoding="utf-8")  # nothing written in it
    if every:
        old_design_path(course_ctx, CHAT["id"]).write_text("", encoding="utf-8")
    course_ctx.ui = FakeUI(choices=[REVIEW_DESIGN, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    folder = old.parent if every else design_path(course_ctx).parent
    assert f"Your design files go in {shown_path(folder)}" in course_ctx.ui.text


def test_first_page_offers_write_a_design(course_ctx):
    course_ctx.ui = FakeUI(choices=[1, 0, NEXT, back_to_menu(MIDDLE_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC)

    first = ["Next page", "Write a design", "Back to the course menu"]
    asked = choices_asked(course_ctx)
    assert asked[0] == first
    assert asked[1] == [NOTES_LABEL, "Back"]
    assert asked[2] == first  # still on the first page
    assert asked[3] == MIDDLE_PAGE  # not offered in between
    assert design_path(course_ctx).read_text(encoding="utf-8") == TEMPLATE

    edit_topic(course_ctx, "01-demo-topic", design_prompts=[])
    course_ctx.ui = FakeUI(choices=[1, LEAVE])
    read_topic(course_ctx, TOPIC, start=0)
    assert choices_asked(course_ctx)[0] == ["Next page", "Back to the course menu"]


def test_topic_without_exercise_offers_none(both_courses, monkeypatch):
    ctx = both_courses
    topic = ctx.content.topics["s02-link-shortener"]
    assert topic.meta.exercise is None
    last = [
        "Take the quiz",
        "See the project idea",
        "Write a design",
        "Review my design (needs AI)",
        "Previous page",
        "Back to the course menu",
    ]
    ctx.ui = FakeUI(choices=[back_to_menu(last), LEAVE])

    read_topic(ctx, topic.id, start=4)

    assert choices_asked(ctx)[0] == last

    # Its row in /stats names no exercise; a topic with one does.
    ctx.ui = FakeUI()
    show_stats(ctx)
    rows = [line.rstrip() for line in ctx.ui.text.splitlines()]
    [shortener] = [row for row in rows if "link shortener" in row]
    [caching] = [row for row in rows if "Caching" in row]
    assert caching.endswith("not solved") and "solved" not in shortener

    # Nothing asks for "the next exercise" in its place.
    def opened(*args, **kwargs):
        raise AssertionError("opened an exercise")

    monkeypatch.setattr(services, "open_exercise", opened)
    assert services._open_topic_exercise(ctx, topic) is None


def test_review_creates_template_when_missing(course_ctx):
    fake = with_ai(course_ctx)

    assert services.review_design(course_ctx, DESIGN) is None

    path = design_path(course_ctx)
    assert path.read_text(encoding="utf-8") == TEMPLATE
    assert shown_path(path) in course_ctx.ui.text
    assert fake.requests == [] and course_ctx.ui.asked == []  # no consent asked either
    assert course_ctx.progress.help_events(None) == []


def test_review_creates_template_even_without_ai_setup(course_ctx):
    assert services.review_design(course_ctx, DESIGN) is None

    assert design_path(course_ctx).read_text(encoding="utf-8") == TEMPLATE


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("", "You haven't written anything in {path} yet."),
        (" \n\n\t\n", "You haven't written anything in {path} yet."),
        ("x" * 20_001, "{path} has 20,001 characters; a review takes at most 20,000."),
    ],
)
def test_review_refuses_empty_or_huge_file(course_ctx, text, said):
    fake = with_ai(course_ctx)
    path = write_design(course_ctx, text)

    assert services.review_design(course_ctx, DESIGN) is None

    assert said.format(path=shown_path(path)) in course_ctx.ui.text
    assert fake.requests == [] and course_ctx.ui.asked == []
    assert path.read_text(encoding="utf-8") == text  # never rewritten


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("", "You haven't written anything in {path} yet."),
        ("x" * 20_001, "{path} has 20,001 characters; a review takes at most 20,000."),
    ],
)
def test_a_blank_or_too_long_design_says_so_before_ai_setup(course_ctx, text, said):
    path = write_design(course_ctx, text)  # course_ctx has no AI set up

    assert services.review_design(course_ctx, DESIGN) is None

    assert said.format(path=shown_path(path)) in course_ctx.ui.text


@pytest.mark.parametrize(
    ("text", "sent"),
    [
        ("😀" * 20_000, True),  # 80,000 bytes, 20,000 characters
        ("é" * 20_001, False),  # 40,002 bytes, 20,001 characters
    ],
)
def test_the_limit_counts_characters_not_bytes(course_ctx, text, sent):
    fake = with_ai(course_ctx, [REVIEW])
    path = write_design(course_ctx, text)

    services.review_design(course_ctx, DESIGN)

    assert len(fake.requests) == int(sent)
    if not sent:
        said = f"{shown_path(path)} has 20,001 characters; a review takes at most 20,000."
        assert said in course_ctx.ui.text


def test_a_file_certainly_too_long_is_not_read(course_ctx, monkeypatch):
    fake = with_ai(course_ctx)
    path = write_design(course_ctx, "x" * 80_001)  # more than 4 bytes a character allowed
    failing_on(monkeypatch, "read_text", path, AssertionError("read whole"))

    assert services.review_design(course_ctx, DESIGN) is None

    said = f"{shown_path(path)} has more than 20,000 characters; a review takes at most 20,000."
    assert said in course_ctx.ui.text
    assert fake.requests == []


def test_an_unreadable_design_says_why(course_ctx):
    path = design_path(course_ctx)
    path.mkdir(parents=True)  # a folder where the file should be

    with pytest.raises(AEPError) as info:
        services.review_design(course_ctx, DESIGN)

    assert str(info.value) == f"Couldn't read the file ({os.strerror(errno.EISDIR)}): {path}"


def test_a_design_folder_that_cant_be_made_says_why(course_ctx):
    course_ctx.workspace_root.mkdir(parents=True, exist_ok=True)
    (course_ctx.workspace_root / "designs").write_text("a file, not a folder")
    folder = design_path(course_ctx).parent

    with pytest.raises(AEPError) as info:
        services.review_design(course_ctx, DESIGN)

    assert str(info.value) == f"Couldn't create the folder ({os.strerror(errno.EEXIST)}): {folder}"


def test_a_design_file_that_cant_be_created_says_why(course_ctx, monkeypatch):
    path = design_path(course_ctx)
    failing_on(monkeypatch, "open", path, denied())

    with pytest.raises(AEPError) as info:
        services.review_design(course_ctx, DESIGN)

    assert str(info.value) == f"Couldn't create the file ({os.strerror(errno.EACCES)}): {path}"
    assert not path.exists()


@pytest.mark.parametrize(
    "template",
    [TEMPLATE, TEMPLATE.replace("\n\n", "\n\n\n") + "   \n", TEMPLATE.replace("\n", "\r\n")],
)
def test_an_untouched_template_counts_as_empty(course_ctx, template):
    fake = with_ai(course_ctx)
    path = write_design(course_ctx, template)

    assert services.review_design(course_ctx, DESIGN) is None

    assert f"You haven't written anything in {shown_path(path)} yet." in course_ctx.ui.text
    assert fake.requests == []


def test_a_design_at_the_limit_is_sent(course_ctx):
    fake = with_ai(course_ctx, [REVIEW])
    write_design(course_ctx, "x" * 20_000)

    services.review_design(course_ctx, DESIGN)

    assert len(fake.requests) == 1


def test_review_of_an_unknown_prompt_names_the_ones_there_are(course_ctx):
    notes = course_ctx.content.topics[TOPIC].meta.design_prompts[0].model_dump()
    edit_topic(course_ctx, "01-demo-topic", design_prompts=[notes, CHAT])
    with_ai(course_ctx)

    with pytest.raises(NotFoundError) as info:
        services.review_design(course_ctx, "dp-01-chat-memroy")

    assert str(info.value) == "There is no design prompt called 'dp-01-chat-memroy'."
    # The close match first, then the rest in course order.
    assert info.value.hint == "Choose one of: dp-01-chat-memory, dp-01-notes-search."
    assert not (course_ctx.workspace_root / "designs").exists()
    assert course_ctx.ui.asked == []


def test_review_needs_ai_setup(course_ctx):
    write_design(course_ctx)

    with pytest.raises(NotConfiguredError, match="AI isn't set up yet.") as info:
        services.review_design(course_ctx, DESIGN)

    assert info.value.hint == "Run `practice setup`."
    assert course_ctx.ui.asked == [] and course_ctx.ui.output == []


def test_review_asks_consent(course_ctx):
    fake = with_ai(course_ctx, [REVIEW])
    course_ctx.ui = FakeUI(confirms=[False])
    write_design(course_ctx)

    assert services.review_design(course_ctx, DESIGN) is None

    [(kind, question, _)] = course_ctx.ui.asked
    assert kind == "confirm" and question.startswith("AI help sends what you ask about to fake:")
    assert "for a design review, the design prompt, its checklist and your design file" in question
    assert "Nothing was sent." in course_ctx.ui.text
    assert fake.requests == [] and course_ctx.progress.help_events(None) == []
    assert course_ctx.progress.get_flag("consent_tutor") is None

    course_ctx.ui = FakeUI(confirms=[True])
    services.review_design(course_ctx, DESIGN)

    assert len(course_ctx.ui.asked) == 1 and len(fake.requests) == 1
    assert course_ctx.progress.get_flag("consent_tutor") == "v3:fake"


def test_one_yes_covers_asks_and_reviews(course_ctx):
    fake = with_ai(course_ctx, ["A token is a piece of text.", REVIEW, "Again."])
    write_design(course_ctx)

    ask(course_ctx, "why?")  # asks consent
    services.review_design(course_ctx, DESIGN)  # asks nothing
    ask(course_ctx, "and?")  # nor does this

    assert [kind for kind, _, _ in course_ctx.ui.asked] == ["confirm"]
    assert len(fake.requests) == 3


def test_a_yes_to_the_older_question_is_asked_again_for_a_review(course_ctx):
    fake = with_ai(course_ctx, [REVIEW])
    course_ctx.progress.set_flag("consent_tutor", "v2:fake")
    write_design(course_ctx)

    services.review_design(course_ctx, DESIGN)

    assert [kind for kind, _, _ in course_ctx.ui.asked] == ["confirm"]
    assert len(fake.requests) == 1
    assert course_ctx.progress.get_flag("consent_tutor") == "v3:fake"


def test_review_redacts_and_sends_prompt_checklist_file(course_ctx):
    key = "sk-ant-api03-" + "K" * 40
    fake = with_ai(course_ctx, [f"Fine. Your key {key} should not be in a design."])
    write_design(course_ctx, f"\n# Notes search\n\nSplit at headings. Token: {key}\n\n")

    response = services.review_design(course_ctx, DESIGN)

    [request] = fake.requests
    assert request.system == f"{load_prompt('preamble')}\n\n{load_prompt('design_review')}"
    assert [message.role for message in request.messages] == ["user"]
    assert request.messages[0].text == (
        "DESIGN PROMPT\nDesign a search over one person's notes.\n\n"
        "CHECKLIST\n"
        "1. Says how notes are split\n"
        "2. Says how results are ranked\n"
        "3. Says how quality is measured\n\n"
        "THEIR DESIGN\n# Notes search\n\nSplit at headings. Token: [REDACTED]"
    )
    assert request.max_tokens == LONG_REPLY_TOKENS
    assert not request.web_search and request.attachments == ()
    # The UI redacts what it shows (FakeUI doesn't); the review returned is redacted too.
    assert (
        response is not None
        and response.text == "Fine. Your key [REDACTED] should not be in a design."
    )


def test_review_records_help_event(course_ctx):
    with_ai(course_ctx, [REVIEW])
    write_design(course_ctx)

    response = services.review_design(course_ctx, DESIGN)

    assert response is not None and response.text == REVIEW
    assert REVIEW in course_ctx.ui.text
    # The prompt's id only: neither the design nor the review is kept.
    assert course_ctx.progress.help_events(None) == [("design_review", DESIGN)]


def test_a_design_review_is_no_help_with_any_exercise(course_ctx):
    open_exercise(course_ctx, exercise_id="ai-99-demo")
    with_ai(course_ctx, [REVIEW])
    write_design(course_ctx)
    services.review_design(course_ctx, DESIGN)

    reference = course_ctx.content.exercises["ai-99-demo"].reference_path.read_text()
    write_solution(course_ctx, reference)

    assert check(course_ctx).record.solved_without_ai is True
    assert course_ctx.progress.help_events("ai-99-demo") == []
    assert get_stats(course_ctx).without_ai == 1


def test_review_shows_usage_line(course_ctx):
    fake = metered_ctx(course_ctx, [REVIEW])
    write_design(course_ctx)

    services.review_design(course_ctx, DESIGN)

    cost = dollars("anthropic", fake.model, METERED)
    assert cost is not None  # the default model's price is known
    text = course_ctx.ui.text
    assert course_ctx.ui.output[-1].strip() == (
        "This review used 300,000 tokens in and 70,000 out, and no web searches: "
        f"about ${cost:.2f} at list prices."
    )
    assert text.index(REVIEW) < text.index("This review used")


def test_an_empty_review_that_was_billed_shows_the_cost_line_then_the_error(course_ctx):
    """A reasoning model can spend its tokens thinking and send no text."""
    metered_ctx(course_ctx, [""])
    write_design(course_ctx)

    with pytest.raises(AIError, match="The model sent an empty reply."):
        services.review_design(course_ctx, DESIGN)

    assert course_ctx.ui.output[-1].startswith("This review used 300,000 tokens in")
    assert course_ctx.progress.help_events(None) == []  # nothing was shown


def test_an_empty_review_with_no_usage_shows_only_the_error(course_ctx):
    with_ai(course_ctx, [""])
    write_design(course_ctx)

    with pytest.raises(AIError, match="The model sent an empty reply."):
        services.review_design(course_ctx, DESIGN)

    assert "this review used" not in course_ctx.ui.text


def test_a_review_whose_provider_reports_no_usage_says_so(course_ctx):
    with_ai(course_ctx, [REVIEW])
    write_design(course_ctx)

    services.review_design(course_ctx, DESIGN)

    assert course_ctx.ui.output[-1].strip() == NO_USAGE


def test_a_cancelled_review_counts_and_still_shows_the_cost_line(course_ctx):
    with_ai(course_ctx, [REVIEW])
    course_ctx.ui = FakeUI(confirms=[True], cancel_after=1)
    write_design(course_ctx)

    response = services.review_design(course_ctx, DESIGN)

    assert response is not None and response.text == REVIEW[: len(REVIEW) // 3].strip()
    assert course_ctx.ui.output[-2:] == ["(cancelled)", NO_USAGE + "\n"]
    assert course_ctx.progress.help_events(None) == [("design_review", DESIGN)]


# The reader's way to the design review.


def test_a_topic_without_design_prompts_offers_no_design(course_ctx):
    edit_topic(course_ctx, "01-demo-topic", design_prompts=[])
    without = [item for item in LAST_PAGE if "design" not in item]
    course_ctx.ui = FakeUI(choices=[back_to_menu(without), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert choices_asked(course_ctx)[0] == without


def test_write_a_design_lists_the_prompts_and_starts_the_file(course_ctx):
    notes = course_ctx.content.topics[TOPIC].meta.design_prompts[0].model_dump()
    edit_topic(course_ctx, "01-demo-topic", design_prompts=[notes, CHAT])
    course_ctx.ui = OrderedUI(choices=[WRITE_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert ("choose", "Which design?", [NOTES_LABEL, CHAT_LABEL, "Back"]) in course_ctx.ui.asked
    path = design_path(course_ctx)
    assert path.read_text(encoding="utf-8") == TEMPLATE
    assert not design_path(course_ctx, CHAT["id"]).exists()
    assert in_order(
        course_ctx.ui.text,
        "<asked: Which design?>",
        "Design a search over one person's notes.",
        "Checklist:",
        "  • Says how notes are split",
        "  • Says how results are ranked",
        "  • Says how quality is measured",
        shown_path(path),
        "<asked: What next?>",
    )
    assert choices_asked(course_ctx)[2] == LAST_PAGE  # back on the last page


def test_write_a_design_keeps_a_design_already_written(course_ctx):
    path = write_design(course_ctx)
    course_ctx.ui = FakeUI(choices=[WRITE_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert path.read_text(encoding="utf-8") == WRITTEN
    assert f"Your design file: {shown_path(path)}" in course_ctx.ui.text


def test_back_from_the_design_list_writes_nothing(course_ctx):
    course_ctx.ui = FakeUI(choices=[WRITE_DESIGN, 1, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert choices_asked(course_ctx)[1] == [NOTES_LABEL, "Back"]
    assert choices_asked(course_ctx)[2] == LAST_PAGE
    assert not (course_ctx.workspace_root / "designs").exists()


def test_review_is_offered_for_the_designs_written(course_ctx):
    notes = course_ctx.content.topics[TOPIC].meta.design_prompts[0].model_dump()
    edit_topic(course_ctx, "01-demo-topic", design_prompts=[notes, CHAT])
    write_design(course_ctx, prompt_id=CHAT["id"])
    write_design(course_ctx, TEMPLATE)  # the notes design: still the template
    fake = with_ai(course_ctx, [REVIEW])
    course_ctx.ui = FakeUI(
        confirms=[True], choices=[REVIEW_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE]
    )

    read_topic(course_ctx, TOPIC, start=2)

    asked = choices_asked(course_ctx)
    assert asked[0] == LAST_PAGE
    assert ("choose", "Review which design?", [CHAT_LABEL, "Back"]) in course_ctx.ui.asked
    [request] = fake.requests
    assert "Design the memory for a chat assistant" in request.messages[0].text
    assert REVIEW in course_ctx.ui.text and NO_USAGE in course_ctx.ui.text
    assert asked[2] == LAST_PAGE  # back on the last page
    assert course_ctx.progress.help_events(None) == [("design_review", CHAT["id"])]


def test_a_review_from_the_reader_without_ai_says_how_to_set_it_up(course_ctx):
    write_design(course_ctx)
    course_ctx.ui = FakeUI(choices=[REVIEW_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert "AI isn't set up yet.\nRun `practice setup`." in course_ctx.ui.text
    assert choices_asked(course_ctx)[2] == LAST_PAGE  # the reader carries on


def test_back_from_the_review_list_sends_nothing(course_ctx):
    fake = with_ai(course_ctx)
    write_design(course_ctx)
    course_ctx.ui = FakeUI(choices=[REVIEW_DESIGN, 1, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    assert choices_asked(course_ctx)[1] == [NOTES_LABEL, "Back"]
    assert [kind for kind, _, _ in course_ctx.ui.asked] == ["choose"] * 4  # no consent
    assert fake.requests == []


@pytest.mark.parametrize("text", [None, TEMPLATE])  # no file yet, or the template untouched
def test_a_review_with_nothing_written_says_so_and_names_the_folder(course_ctx, text):
    if text is not None:
        write_design(course_ctx, text)
    fake = with_ai(course_ctx)
    course_ctx.ui = FakeUI(choices=[REVIEW_DESIGN, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    folder = design_path(course_ctx).parent
    text_shown = course_ctx.ui.text
    assert "You haven't written any of this topic's designs yet" in text_shown
    assert f"Your design files go in {shown_path(folder)}" in text_shown
    assert choices_asked(course_ctx)[1] == LAST_PAGE  # straight back to the page's question
    assert fake.requests == [] and course_ctx.ui.asked[1][1] == "What next?"
    assert folder.exists() == (text is not None)  # nothing made just for the message


class WritingUI(FakeUI):
    """A FakeUI that writes the design the first time it asks "What next?", as a learner
    might while the question waits."""

    def __init__(self, path, **queues):
        super().__init__(**queues)
        self.path = path

    def choose(self, question, options, *, default=None):
        if question == "What next?" and not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(WRITTEN, encoding="utf-8")
        return super().choose(question, options, default=default)


def test_a_design_written_while_the_page_waits_can_be_reviewed(course_ctx):
    fake = with_ai(course_ctx, [REVIEW])
    course_ctx.ui = WritingUI(
        design_path(course_ctx),
        confirms=[True],
        choices=[REVIEW_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE],
    )

    read_topic(course_ctx, TOPIC, start=2)

    assert ("choose", "Review which design?", [NOTES_LABEL, "Back"]) in course_ctx.ui.asked
    assert len(fake.requests) == 1


def test_write_a_design_that_cant_start_the_file_shows_why(course_ctx):
    course_ctx.workspace_root.mkdir(parents=True, exist_ok=True)
    (course_ctx.workspace_root / "designs").write_text("a file, not a folder")
    course_ctx.ui = FakeUI(choices=[WRITE_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)

    folder = design_path(course_ctx).parent
    assert f"Couldn't create the folder ({os.strerror(errno.EEXIST)}): {folder}" in (
        course_ctx.ui.text
    )
    assert choices_asked(course_ctx)[2] == LAST_PAGE  # the reader carries on


def test_a_design_that_cant_be_read_is_listed_and_the_review_says_why(course_ctx, monkeypatch):
    fake = with_ai(course_ctx)
    path = write_design(course_ctx)
    failing_on(monkeypatch, "read_text", path, denied())
    course_ctx.ui = FakeUI(choices=[REVIEW_DESIGN, 0, back_to_menu(LAST_PAGE), LEAVE])

    read_topic(course_ctx, TOPIC, start=2)  # the page and its choices still show

    assert ("choose", "Review which design?", [NOTES_LABEL, "Back"]) in course_ctx.ui.asked
    assert f"Couldn't read the file ({os.strerror(errno.EACCES)}): {path}" in course_ctx.ui.text
    assert choices_asked(course_ctx)[2] == LAST_PAGE
    assert fake.requests == []


# --- Choosing a course ------------------------------------------------------------------------

WHICH_COURSE = "Which course?"
ALPHA, BETA, BACK_FROM_PICKER = 0, 1, 2  # the picker's choices, in course order


def alpha_menu(first="Start: 1 · Alpha basics"):
    return [first, "Learn a topic", "Test your alpha skills", "Project ideas", "Leave the course"]


def test_course_picker_lists_visible_courses(both_courses):
    ctx = both_courses
    ctx.ui = FakeUI(choices=[BACK_FROM_PICKER])

    assert course_menu(ctx) is None

    picker = ["Alpha course   1 topic · not started", "Beta course   2 topics · not started"]
    assert ctx.ui.asked == [("choose", WHICH_COURSE, [*picker, "Back"])]
    assert ctx.ui.output == []  # "Back" leaves quietly

    # A page read starts a course; a topic with every page read and every question asked is
    # finished.
    ctx.progress.mark_page_read("s01-caching", "01-what-a-cache-is.md")
    for page in ("01-words.md", "02-counting.md", "03-limits.md"):
        ctx.progress.mark_page_read("t01-alpha-basics", page)
    ctx.ui = AnsweringUI(ctx.content.recall)
    run_topic_quiz(ctx, "t01-alpha-basics")
    ctx.ui = FakeUI(choices=[BETA, LEAVE])

    course_menu(ctx)

    (_, question, options), (_, title, menu) = ctx.ui.asked
    assert question == WHICH_COURSE
    picker = ["Alpha course   1 topic · 1 finished", "Beta course   2 topics · 0 finished"]
    assert options == [*picker, "Back"]
    # The course chosen opens its own menu, which carries on in that course.
    assert title == "Beta course"
    assert menu[0] == "Continue: 1 · Caching (page 2 of 3)"


def test_course_picker_counts_a_test_as_a_start(both_courses):
    # The same rule as /stats: a test alone starts a course, though no page is read.
    ctx = both_courses
    ctx.progress.record_course_test("quick", {"s01-caching": (0, 1)}, course="beta")
    ctx.ui = FakeUI(choices=[BACK_FROM_PICKER])

    assert course_menu(ctx) is None

    picker = ["Alpha course   1 topic · not started", "Beta course   2 topics · 0 finished"]
    assert ctx.ui.asked == [("choose", WHICH_COURSE, [*picker, "Back"])]


def test_one_visible_course_skips_the_picker(both_courses):
    ctx = both_courses
    hide_drafts(ctx)
    ctx.ui = FakeUI(choices=[LEAVE])

    course_menu(ctx)

    assert ctx.ui.asked == [("choose", "Alpha course", alpha_menu())]

    # Nor does a test of every topic ask which course.
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])  # back to the menu, leave
    run_course_test(ctx, kind="quick", rng=random.Random(1))
    assert WHICH_COURSE not in [question for _, question, _ in ctx.ui.asked]
    [record] = ctx.progress.course_tests()
    assert (record.course, list(record.scores)) == ("alpha", ["t01-alpha-basics"])


def test_each_course_menu_names_its_test(both_courses):
    ctx = both_courses
    ctx.progress.mark_page_read("s01-caching", "01-what-a-cache-is.md")

    ctx.ui = FakeUI(choices=[LEAVE])
    course_menu(ctx, "alpha")
    # A page read in another course doesn't start this one.
    assert ctx.ui.asked == [("choose", "Alpha course", alpha_menu())]

    # Each menu works on its own course's topics: its list, its projects.
    ctx.ui = FakeUI(choices=[LEARN_A_TOPIC, 2, PROJECT_IDEAS, LEAVE])  # 2: back, after its two
    course_menu(ctx, "beta")
    menu, topics, again, _ = ctx.ui.asked
    assert menu[1] == "Beta course"
    beta_menu = ["Learn a topic", "Test your beta skills", "Project ideas", "Leave the course"]
    assert menu[2][1:] == beta_menu
    assert topics[2] == ["Caching", "Design a link shortener", "Back to the course menu"]
    assert again[1] == "Beta course"
    text = ctx.ui.text
    assert "Measure a cache" in text and "Shorten your own links" in text
    assert "Alpha basics" not in text and "Count the words in your notes" not in text

    # Its title may be given in place of its id, in any case.
    ctx.ui = FakeUI(choices=[LEAVE])
    course_menu(ctx, "BETA course")
    assert ctx.ui.asked[0][1] == "Beta course"


def test_topics_from_two_courses_cannot_share_a_test(both_courses):
    ctx = both_courses

    for refs in (["t01-alpha-basics", "s01-caching"], ["1", "s1"], ["t1", "link-shortener"]):
        with pytest.raises(AEPError, match="Topics from different courses can't share a test."):
            run_course_test(ctx, kind="quick", topic_refs=refs)
    # Nor may a topic be of another course than the one named.
    with pytest.raises(AEPError, match="s01-caching is in Beta course, not Alpha course."):
        run_course_test(ctx, kind="quick", topic_refs=["1", "s1"], course_id="alpha")

    assert ctx.ui.asked == []
    assert ctx.progress.course_tests() == []

    # In a course's menu, a topic picked from another course is refused, and asked again.
    ctx.ui = FakeUI(choices=[TEST_SKILLS, PICK_TOPICS, LEAVE], texts=["1, s1", ""])
    course_menu(ctx, "alpha")
    assert "s01-caching is in Beta course, not Alpha course." in ctx.ui.text
    assert [kind for kind, _, _ in ctx.ui.asked].count("ask_text") == 2
    assert ctx.progress.course_tests() == []


def test_course_test_records_its_course(both_courses):
    ctx = both_courses
    beta = {"s01-caching", "s02-link-shortener"}

    # The second course, from the picker, then its menu's test of every topic.
    ctx.ui = AnsweringUI(
        ctx.content.recall, choices=[BETA, TEST_SKILLS, ALL_TOPICS, QUICK, 0, LEAVE]
    )
    course_menu(ctx)
    [record] = ctx.progress.course_tests()
    assert (record.course, set(record.scores)) == ("beta", beta)

    # A test that names no course and no topic asks which course; one that names either
    # doesn't.
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[BETA, 0, LEAVE])
    run_course_test(ctx, kind="quick", rng=random.Random(1))
    assert ctx.ui.asked[0][1] == WHICH_COURSE
    for options in ({"course_id": "beta"}, {"topic_refs": ["s2", "caching"]}):
        ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])
        run_course_test(ctx, kind="quick", rng=random.Random(1), **options)
        assert WHICH_COURSE not in [question for _, question, _ in ctx.ui.asked]
    assert [(r.course, set(r.scores)) for r in ctx.progress.course_tests()] == [("beta", beta)] * 4

    # Back from the picker asks nothing more and stores nothing.
    ctx.ui = FakeUI(choices=[BACK_FROM_PICKER])
    assert run_course_test(ctx, kind="quick") is None
    assert len(ctx.progress.course_tests()) == 4


def test_a_bare_number_names_the_named_courses_topic(both_courses):
    ctx = both_courses

    # Pick topics in beta's menu: "1" is beta's topic 1, though alpha has a topic 1 too.
    ctx.ui = AnsweringUI(
        ctx.content.recall, choices=[TEST_SKILLS, PICK_TOPICS, QUICK, 0, LEAVE], texts=["1"]
    )
    course_menu(ctx, "beta")
    # A test with topics and a course named.
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])
    run_course_test(ctx, kind="quick", topic_refs=["2"], course_id="beta", rng=random.Random(1))
    assert [(r.course, list(r.scores)) for r in ctx.progress.course_tests()] == [
        ("beta", ["s02-link-shortener"]),
        ("beta", ["s01-caching"]),
    ]

    # Printing a topic's pages, and its quiz.
    ctx.ui = FakeUI()
    show_topic_pages(ctx, "2", course_id="beta")
    assert "2 · Design a link shortener · page 5 of 5" in ctx.ui.text
    ctx.ui = AnsweringUI(ctx.content.recall)
    answers = run_topic_quiz(ctx, "1", course_id="beta")
    caching = [q.id for q in ctx.content.recall.values() if q.topic == "s01-caching"]
    assert sorted(a.question_id for a in answers) == sorted(caching)


def test_a_course_without_topics_says_so_when_named(both_courses, two_courses):
    gamma = two_courses / "courses/gamma"
    gamma.mkdir()
    course_yaml = {
        "id": "gamma",
        "title": "Gamma course",
        "subject": "gamma",
        "order": 3,
        "draft": True,
        "topic_prefix": "g",
        "recall_track": "python",
        "groups": [{"first": 1, "last": 1, "kind": "problems", "pages": [5, 7]}],
    }
    (gamma / "course.yaml").write_text(yaml.safe_dump(course_yaml), encoding="utf-8")
    ctx = both_courses
    ctx.content = visible_content(load_content(two_courses), show_drafts=True)
    assert "gamma" in ctx.content.courses

    # It isn't offered, having nothing to open...
    ctx.ui = FakeUI(choices=[BACK_FROM_PICKER])
    course_menu(ctx)
    assert [label.split("   ")[0] for label in ctx.ui.asked[0][2]] == [
        "Alpha course",
        "Beta course",
        "Back",
    ]
    # ...and named, by id or title, it is said to have no topics yet.
    for named in (
        lambda: course_menu(ctx, "gamma"),
        lambda: run_course_test(ctx, kind="quick", course_id="GAMMA course"),
        lambda: read_topic(ctx, "1", course_id="gamma"),
    ):
        with pytest.raises(NotFoundError, match="^Gamma course has no topics yet.$"):
            named()
    with pytest.raises(NotFoundError, match="There is no course called 'delta'."):
        course_menu(ctx, "delta")


# --- A course that is hidden ------------------------------------------------------------------


def hide_drafts(ctx):
    ctx.content = visible_content(ctx.content, show_drafts=False)


def open_and_solve_the_beta_exercise(ctx):
    exercise = open_exercise(ctx, exercise_id="sd-99-cache")
    solution = exercise.reference_path.read_text(encoding="utf-8")
    solution_path(ctx.workspace_root, exercise.id).write_text(solution, encoding="utf-8")
    assert check(ctx).record.newly_solved


def test_progress_in_a_hidden_course_is_ignored(both_courses, monkeypatch):
    ctx = both_courses
    full = ctx.content
    # With drafts shown: read a beta page, take an alpha test, then one of both courses (as
    # could be stored before a test was held to one course) and one of beta alone, so the
    # latest test is wholly hidden. Then solve beta's exercise.
    ctx.ui = FakeUI(choices=[1])  # back to the course menu
    monkeypatch.setattr(services, "course_menu", lambda ctx, course_id=None: None)
    read_topic(ctx, "s01-caching")
    # Only alpha is answered wrong, so it is offered before the course menu.
    ctx.ui = AnsweringUI(full.recall, wrong={"t01-alpha-basics"}, choices=[1])
    run_course_test(ctx, kind="full", topic_refs=["t01-alpha-basics"], rng=random.Random(1))
    both = {"t01-alpha-basics": (0, 3), "s01-caching": (3, 3)}
    ctx.progress.record_course_test("full", both, course="alpha")
    ctx.ui = AnsweringUI(full.recall, choices=[0])
    run_course_test(ctx, kind="full", topic_refs=["s01-caching"], rng=random.Random(1))
    monkeypatch.undo()
    ctx.ui = FakeUI()
    open_and_solve_the_beta_exercise(ctx)
    assert any(qid.startswith("sd-") for qid in ctx.progress.recall_cards())

    hide_drafts(ctx)
    hidden = [
        "beta",
        "system-design",
        "system design",
        "s01-",
        "s02-",
        "sd-99-cache",
        "sd-r9",
        *(t.meta.title for t in full.topics.values() if t.course == "beta"),
        *(q.question for q in full.recall.values() if q.track == "system-design"),
    ]

    # /stats
    ctx.ui = FakeUI()
    show_stats(ctx)
    text = ctx.ui.text
    assert "Solved without AI: 0   With help: 0" in text
    stats = get_stats(ctx)
    alpha_cards = [c for q, c in ctx.progress.recall_cards().items() if q in ctx.content.recall]
    assert stats.recall_answered == sum(c.seen for c in alpha_cards) > 0
    assert not stats.by_track_level
    # The latest test with anything still shown, cut to what is shown.
    assert list(course_stats(ctx, "alpha").last_test.scores) == ["t01-alpha-basics"]
    assert "Last test:" in text and "0 of 3 questions correct" in text
    shown = [text]

    # /course: the menu, its list of topics, and the printed list
    ctx.ui = FakeUI(choices=[1, 1, 4])  # learn a topic, back, leave
    course_menu(ctx)
    show_topics(ctx)
    shown += [ctx.ui.text, str(ctx.ui.asked)]

    # /recall, long enough after that every card is due
    ctx.ui = AnsweringUI(ctx.content.recall)
    recall_round(ctx, count=100, today=date.today() + timedelta(days=60))
    assert all(a.startswith("ai-") for a in answered(ctx))
    shown += [ctx.ui.text, str(ctx.ui.asked)]

    # /session
    ctx.ui = AnsweringUI(ctx.content.recall)
    assert run_session(ctx) is None
    shown += [ctx.ui.text, str(ctx.ui.asked)]

    for name in hidden:
        for output in shown:
            assert name.casefold() not in output.casefold()


def test_no_course_test_left_to_show_once_hidden(both_courses):
    ctx = both_courses
    ctx.progress.record_course_test("quick", {"s01-caching": (1, 1)}, course="beta")
    hide_drafts(ctx)

    assert course_stats(ctx, "alpha").last_test is None


@pytest.mark.parametrize("command", [check, hint, reference_solution, resolve_exercise])
def test_a_current_exercise_in_a_hidden_course_counts_as_none(both_courses, command):
    ctx = both_courses
    open_exercise(ctx, exercise_id="sd-99-cache")
    hide_drafts(ctx)

    with pytest.raises(NotFoundError, match="No exercise is open") as info:
        command(ctx, None) if command is resolve_exercise else command(ctx)

    assert "sd-99-cache" not in f"{info.value} {info.value.hint}"


def test_the_hidden_courses_track_is_unknown(both_courses):
    ctx = both_courses
    hide_drafts(ctx)

    with pytest.raises(AEPError, match="Unknown track") as info:
        open_exercise(ctx, track="system-design")

    assert "system-design" not in info.value.hint
