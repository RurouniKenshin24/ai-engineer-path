import io
import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from fakes import FakeUI
from rich.console import Console
from rich.markdown import Markdown

from aep.ai.redact import for_terminal
from aep.checker import CheckedTest, CheckResult
from aep.content import DesignPrompt, load_content
from aep.course import TopicStatus, course_topics, topic_status
from aep.errors import NotFoundError
from aep.progress import CheckRecord, CourseTestRecord, Stats, TrackLevelCount
from aep.render import (
    banner,
    check_report,
    course_stats,
    design_prompt,
    error,
    exercise_card,
    lesson_page,
    nothing_left,
    printed_topics,
    projects,
    quiz_result,
    read_more,
    stats_table,
    topic_intro,
    topic_list,
)
from aep.render import test_results as results_screen  # pytest would collect test_results
from aep.services import CheckOutcome, CourseStats
from aep.ui import RichUI
from aep.validate import MAX_FENCED_WIDTH, validate_content

PASS_A = CheckedTest("test_a", True, "")
PASS_B = CheckedTest("test_b", True, "")
FAIL_C = CheckedTest("test_c", False, "assert 1 == 2")
FAIL_D = CheckedTest("test_d", False, "assert 3 == 4")
NOTHING_NEW = CheckRecord(newly_unlocked=False, newly_solved=False, solved_without_ai=None)
UNLOCKED = CheckRecord(newly_unlocked=True, newly_solved=False, solved_without_ai=None)


def shown(renderable) -> str:
    ui = FakeUI()
    ui.show(renderable)
    return ui.text


def report(fixture_exercise, result, record=NOTHING_NEW, **kwargs) -> str:
    return shown(check_report(CheckOutcome(fixture_exercise, result, record), **kwargs))


def stats(**changes) -> Stats:
    nothing = Stats(
        without_ai=0, with_help=0, streak=0, by_track_level={}, recall_answered=0, recall_correct=0
    )
    return replace(nothing, **changes)


@pytest.mark.parametrize(("without_ai", "how"), [(True, "without AI"), (False, "with help")])
def test_all_passed_says_how_it_was_solved(fixture_exercise, without_ai, how):
    result = CheckResult("passed", (PASS_A, PASS_B), "", 0.4)
    record = CheckRecord(newly_unlocked=False, newly_solved=True, solved_without_ai=without_ai)
    assert f"✓ All 2 tests passed — solved {how}" in report(fixture_exercise, result, record)


def test_passing_an_exercise_solved_before(fixture_exercise):
    result = CheckResult("passed", (PASS_A, PASS_B), "", 0.4)
    assert "✓ All 2 tests passed — already solved" in report(fixture_exercise, result)


def test_failures_are_listed_with_the_first_message(fixture_exercise):
    result = CheckResult("failed", (PASS_A, FAIL_C, FAIL_D), "", 0.4)
    text = report(fixture_exercise, result)
    assert "2 of 3 tests failing: test_c, test_d" in text
    assert "assert 1 == 2" in text and "assert 3 == 4" not in text


def test_what_the_first_failing_test_printed_follows_its_message(fixture_exercise):
    printed = "\n".join(f"step {n}" for n in range(1, 21))
    first = CheckedTest("test_c", False, "assert 1 == 2", printed)
    second = CheckedTest("test_d", False, "assert 3 == 4", "from test_d")
    text = report(fixture_exercise, CheckResult("failed", (PASS_A, first, second), "", 0.4))
    assert "Your output (last 15 lines):\nstep 6\n" in text and "step 20" in text
    assert "step 5\n" not in text and "from test_d" not in text
    assert text.index("assert 1 == 2") < text.index("Your output")


def test_short_output_is_shown_whole(fixture_exercise):
    first = CheckedTest("test_c", False, "assert 1 == 2", "[1, 2]\n  indented")
    text = report(fixture_exercise, CheckResult("failed", (first,), "", 0.4))
    assert "Your output:\n[1, 2]\n  indented\n" in text


def test_no_output_block_when_the_failing_test_printed_nothing(fixture_exercise):
    passing_with_output = CheckedTest("test_a", True, "", "printed by a passing test")
    text = report(fixture_exercise, CheckResult("failed", (passing_with_output, FAIL_C), "", 0.4))
    assert "Your output" not in text and "printed by a passing test" not in text


@pytest.mark.parametrize(
    ("shell", "line"), [(False, "Hints unlocked: run `practice hint`"), (True, "/hint unlocked")]
)
def test_newly_unlocked_hints_name_the_hint_command(fixture_exercise, shell, line):
    result = CheckResult("failed", (FAIL_C,), "", 0.4)
    assert line in report(fixture_exercise, result, UNLOCKED, shell=shell).splitlines()
    assert "unlocked" not in report(fixture_exercise, result, shell=shell)


@pytest.mark.parametrize("status", ["failed", "timeout", "error"])
def test_each_side_names_only_its_own_hint_command(fixture_exercise, status):
    result = CheckResult(status, (FAIL_C,), "", 0.4)
    assert "/hint" not in report(fixture_exercise, result, UNLOCKED)
    assert "practice hint" not in report(fixture_exercise, result, UNLOCKED, shell=True)


def test_a_passed_report_lists_every_test_before_the_summary(fixture_exercise):
    text = report(fixture_exercise, CheckResult("passed", (PASS_A, PASS_B), "", 0.4))
    assert text.index("✓ test_a") < text.index("✓ test_b") < text.index("✓ All 2 tests passed")
    assert "✗" not in text


def test_a_failed_report_lists_each_test_in_order_before_the_summary(fixture_exercise):
    result = CheckResult("failed", (PASS_A, FAIL_C, PASS_B, FAIL_D), "", 0.4)
    text = report(fixture_exercise, result)
    marks = ["✓ test_a", "✗ test_c", "✓ test_b", "✗ test_d", "2 of 4 tests failing"]
    positions = [text.index(mark) for mark in marks]
    assert positions == sorted(positions)


@pytest.mark.parametrize("status", ["timeout", "error"])
def test_no_per_test_lines_when_the_tests_did_not_run(fixture_exercise, status):
    module = CheckedTest("test_solution", False, "collection failure")
    text = report(fixture_exercise, CheckResult(status, (module,), "boom", 0.4))
    assert "✓" not in text and "✗" not in text


def test_test_names_are_not_read_as_markup(fixture_exercise):
    named = CheckedTest("test_x[red]", True, "")
    assert "✓ test_x[red]" in report(fixture_exercise, CheckResult("passed", (named,), "", 0.4))


def test_a_mark_stays_with_its_test_name_on_a_narrow_terminal(fixture_exercise):
    names = ["test_basic", "test_keeps_the_order", "test_empty_input", "test_malformed"]
    tests = [CheckedTest(name, True, "") for name in names]
    tests.append(CheckedTest("test_" + "very_long_" * 5, False, ""))
    result = CheckResult("failed", tuple(tests), "", 0.4)
    outcome = CheckOutcome(fixture_exercise, result, NOTHING_NEW)
    console = Console(record=True, width=30, color_system=None, file=io.StringIO())

    console.print(check_report(outcome), crop=False)

    lines = [line.rstrip() for line in console.export_text().splitlines()]
    assert lines[:4] == [f"✓ {name}" for name in names]
    assert lines[4].startswith("✗ test_very_long_") and lines[4].endswith("…")


def test_timeout(fixture_exercise):
    result = CheckResult("timeout", (), "", 20.4)
    text = report(fixture_exercise, result, UNLOCKED)
    assert "Tests timed out after 20s — look for an infinite loop." in text
    assert "Hints unlocked: run `practice hint`" in text


def test_code_that_does_not_load_shows_the_last_15_lines(fixture_exercise):
    output = "\n".join(f"line {n}" for n in range(1, 21)) + "\n\n"
    # A collection error reports the module as a test case; it is not a failing test.
    module = CheckedTest("test_solution", False, "collection failure")
    text = report(fixture_exercise, CheckResult("error", (module,), output, 0.2))
    assert "Your code didn't load:" in text
    assert "line 6" in text and "line 20" in text and "line 5\n" not in text
    assert "failing" not in text and "collection failure" not in text


def test_exercise_card(fixture_exercise, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    card = exercise_card(
        fixture_exercise, tmp_path / "ws/solution.py", "hints locked", helped=False
    )
    text = shown(card)
    assert text.splitlines() == [
        "[py-99-demo] Add two numbers   (easy, ~5 min, no AI yet)",
        "  edit: ws/solution.py",
        "  hints locked",
    ]


def test_exercise_card_outside_the_current_folder(fixture_exercise, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    card = exercise_card(
        fixture_exercise, Path("/elsewhere/solution.py"), "hint 2/3 used", helped=True
    )
    text = shown(card)
    assert "(easy, ~5 min, with help)" in text
    assert "edit: /elsewhere/solution.py" in text and "hint 2/3 used" in text


def test_long_paths_are_not_folded(fixture_exercise, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    long_path = Path("/" + "/".join(["folder"] * 20) + "/solution.py")
    text = shown(exercise_card(fixture_exercise, long_path, "hints locked", helped=False))
    assert f"  edit: {long_path}\n" in text


def test_stats_table():
    by_track_level = {
        ("algorithms", "easy"): TrackLevelCount(0, 1),
        ("python", "medium"): TrackLevelCount(1, 0),
        ("python", "easy"): TrackLevelCount(2, 0),
    }
    text = shown(
        stats_table(
            stats(
                without_ai=3,
                with_help=1,
                streak=1,
                by_track_level=by_track_level,
                recall_answered=10,
                recall_correct=7,
            )
        )
    )
    assert "Solved without AI: 3   With help: 1   Streak: 1 day" in text
    rows = [
        line.split()
        for line in text.splitlines()
        if line.split()[:1] in (["python"], ["algorithms"])
    ]
    assert rows == [
        ["python", "easy", "2", "0"],
        ["python", "medium", "1", "0"],
        ["algorithms", "easy", "0", "1"],
    ]
    assert "Recall: 7 of 10 answers correct" in text


def test_course_stats(two_topics):
    topics = two_topics.content.topics
    first = TopicStatus("t01-demo-topic", 2, 3, 4, 3, "without_ai", 5)
    second = TopicStatus("t02-second-topic", 0, 3, 0, 0, "unsolved", 5)
    # The test also asked about a topic the content no longer has.
    scores = {"t02-second-topic": (0, 3), "t01-demo-topic": (1, 3), "t09-gone": (2, 2)}
    record = CourseTestRecord(1, datetime(2026, 12, 26, 9, 30), "full", scores, "demo")
    statuses = {"t01-demo-topic": first, "t02-second-topic": second}
    stats = CourseStats(0, 2, 2, 6, statuses, record)

    demo = two_topics.content.courses["demo"]

    text = shown(course_stats(stats, topics, demo))

    assert "AI engineering course" in text
    assert "Topics finished: 0 of 2   Pages read: 2 of 6" in text
    lines = text.splitlines()
    rows = [line.split() for line in lines if " topic " in line]
    assert rows == [
        # Each topic's progress: pages read, questions right, the exercise.
        ["1", "Demo", "topic", "2", "of", "3", "3", "of", "4", "without", "AI"],
        ["2", "Second", "topic", "0", "of", "3", "–", "not", "solved"],
        # Below the last test's line, its score in each topic, in course order.
        ["1", "Demo", "topic", "1", "of", "3"],
        ["2", "Second", "topic", "0", "of", "3"],
    ]
    last = "Last test: 2026-12-26 (full): 3 of 8 questions correct"
    assert last in lines
    assert lines.index(last) < [i for i, line in enumerate(lines) if " topic " in line][2]
    assert "gone" not in text
    assert max(map(len, lines)) <= 80
    none_yet = shown(course_stats(replace(stats, last_test=None), topics, demo))
    assert "Last test: none yet" in none_yet
    assert len([line for line in none_yet.splitlines() if " topic " in line]) == 2


@pytest.mark.parametrize(("shell", "command"), [(True, "/course"), (False, "`practice course`")])
def test_nothing_left_counts_drills_and_points_to_the_course(shell, command):
    solved = "You've solved every drill exercise. Nice work!"
    assert shown(nothing_left(filtered=False, shell=shell)).splitlines() == [solved]
    more = shown(nothing_left(filtered=False, more_in_course=True, shell=shell))
    assert more.splitlines() == [solved, f"The courses have more: {command}"]
    filtered = shown(nothing_left(filtered=True, more_in_course=True, shell=shell))
    assert filtered.splitlines() == [
        "No unsolved exercise matches that track and level. Try another."
    ]


@pytest.mark.parametrize(("shell", "command"), [(True, "/course"), (False, "`practice course`")])
def test_finishing_the_drills_points_to_the_course_when_it_has_more(
    fixture_exercise, shell, command
):
    solved = CheckRecord(newly_unlocked=False, newly_solved=True, solved_without_ai=True)
    outcome = CheckOutcome(
        fixture_exercise, CheckResult("passed", [PASS_A], "", 0.1), solved, course_complete=True
    )
    prep = "/prep" if shell else "`practice prep`"
    finished = f"You've finished every drill exercise. Try {prep} to get ready for a specific job."

    lines = shown(check_report(outcome, shell=shell)).splitlines()
    assert lines[-1] == finished

    more = shown(check_report(replace(outcome, more_in_course=True), shell=shell)).splitlines()
    assert more[-2:] == [finished, f"The courses have more: {command}"]


def test_banner():
    text = shown(banner(stats(without_ai=14, streak=6)))
    assert "AI Engineer Path" in text
    assert "Type /course for the courses, or /help for every command." in text
    assert "Rebuild your coding recall. No AI first." in text
    assert "🔥 6-day streak · 14 solved without AI" in text
    assert "streak" not in shown(banner(stats()))


def test_error_shows_message_and_hint():
    text = shown(error(NotFoundError("No exercise is open.", hint="Run `practice next`.")))
    assert text.splitlines() == ["No exercise is open.", "Run `practice next`."]


# --- The course ------------------------------------------------------------------------------


@pytest.fixture
def topic(course_content):
    return load_content(course_content).topics["t01-demo-topic"]


def test_lesson_page_fits_80_columns_and_keeps_a_long_address_whole(topic):
    """Prose wraps at 80 columns. A word too long for any line, such as a link's address, is
    not cut: it goes on a line of its own and runs on, so it can be copied in one piece."""
    long_word = "a" * 120
    address = "https://example.com/" + "x" * 90
    code = "total = " + " + ".join(f"value_{n}" for n in range(30))
    page = (
        f"# A page\n\nProse with {long_word} in it, and [a link]({address}). "
        f"{'More prose follows it. ' * 8}\n\n```python\n{code}\n```\n"
    )
    console = Console(width=80, record=True, file=io.StringIO())

    console.print(lesson_page(topic, 1, page), crop=False)  # as RichUI prints

    lines = console.export_text().splitlines()
    assert "1 · Demo topic · page 2 of 3" in lines
    too_wide = [line.strip() for line in lines if len(line) > 80]
    # A link shows its address after its text: not every terminal shows links.
    assert too_wide == [long_word, f"({address})."]
    assert "More prose follows it." in "".join(lines)
    assert "value_29" in "".join(line.strip() for line in lines)


@pytest.mark.parametrize(
    "before",
    ["- ", "1. ", "> ", "- An outer item\n  - "],
    ids=["bullet", "numbered", "quote", "nested"],
)
def test_a_long_address_in_a_list_or_a_quote_prints_whole(topic, before):
    """Rich cuts a list item's or a quote's lines at the width: a long word in one is still
    shown whole, not cropped or cut in two."""
    address = "https://example.com/" + "x" * 90
    page = f"# A page\n\n{before}See [the docs]({address}) for more on this subject.\n"

    shown_text = _printed(lesson_page(topic, 1, page))

    assert f"({address})" in shown_text
    assert "for more on this subject." in shown_text


def test_every_address_on_the_course_pages_prints_whole_at_80_columns(topic):
    """The real pages, as the reader shows them: no address is broken across lines,
    and no text is lost against Rich's own Markdown, which cuts long words in two."""
    courses = Path(__file__).resolve().parents[1] / "content" / "courses"
    pages = sorted(courses.glob("*/*/*.md"))  # the repo's, not the fixture's
    assert len(pages) > 100
    for path in pages:
        text = path.read_text(encoding="utf-8")
        shown_text = _printed(lesson_page(topic, 0, text))
        for address in re.findall(r"https?://[^\s)\]>`\"'|]+", text):
            address = address.rstrip(".,;:")
            assert address in shown_text, f"{path}: {address} is broken across lines"
        rich_text = _printed(Markdown(for_terminal(text), code_theme="ansi_dark", hyperlinks=False))
        assert _ink(rich_text) in _ink(shown_text), f"{path}: text is lost"


def _printed(renderable) -> str:
    """The renderable as RichUI prints it on an 80-column terminal."""
    console = Console(width=80, record=True, file=io.StringIO())
    console.print(renderable, crop=False)
    return console.export_text()


def _ink(text: str) -> str:
    """The text without spaces, line breaks or a quote's bar, which come with each line."""
    return re.sub(r"[\s▌]", "", text)


def test_topic_intro_fits_80_columns(two_topics):
    first, second = two_topics.content.topics.values()
    summary = " ".join(["Tokens, limits, cost and speed, and what they mean."] * 4)
    assert len(summary) > 200
    long = replace(second, meta=second.meta.model_copy(update={"summary": summary}))
    resource = two_topics.content.resources["python-docs-tutorial"]
    noted = resource.model_copy(update={"title": "A title " * 12, "note": "A note. " * 20})
    console = Console(width=80, record=True, file=io.StringIO())

    console.print(lesson_page(long, 0, "# A page\n", intro=topic_intro(long, [first], [noted])))

    lines = console.export_text().splitlines()
    assert max(len(line) for line in lines) <= 80
    joined = " ".join(line.strip() for line in lines)
    assert summary in joined and "Before this: 1 · Demo topic" in joined
    assert "    https://docs.python.org/3/tutorial/" in lines  # whole, on its own line
    assert "A note. A note." in joined
    assert lines.index("2 · Second topic · page 1 of 3") < lines.index("To prepare:")


def test_read_more_lists_each_resource(topic, course_content):
    resources = load_content(course_content).resources
    found = [resources["fcc-dsa-python"], resources["python-docs-tutorial"]]

    lines = shown(read_more(found)).splitlines()

    assert lines[:2] == ["", "Read more:"]
    assert [line.rstrip() for line in lines[2:]] == [
        "  Learn Data Structures and Algorithms in Python with Visualizations   (video, free)",
        "    https://youtu.be/ybe6EGe_wjo",
        "  The Python Tutorial   (course, free)",
        "    https://docs.python.org/3/tutorial/",
    ]


@pytest.mark.parametrize(
    ("asked", "correct", "exercise", "row"),
    [
        (0, 0, "unsolved", ["–", "not", "solved"]),
        (4, 3, "without_ai", ["3", "of", "4", "without", "AI"]),
        (6, 6, "with_help", ["6", "of", "6", "with", "help"]),
        (0, 0, None, ["–"]),  # a topic with no exercise
    ],
)
def test_topic_list_shows_each_topics_progress(topic, asked, correct, exercise, row):
    status = TopicStatus(topic.id, 2, 3, asked, correct, exercise, questions=6)

    text = shown(topic_list({topic.id: status}, [topic]))

    assert "Pages read" in text and "Questions right" in text and "Exercise" in text
    [line] = [line.split() for line in text.splitlines() if "Demo topic" in line]
    assert line == ["1", "Demo", "topic", "2", "of", "3", *row]


def test_topic_list_shows_groups(two_courses):
    content = load_content(two_courses)

    def rows(course_id):
        course = content.courses[course_id]
        topics = course_topics(content, course_id).values()
        statuses = {t.id: topic_status(t, {}, {}, {}, content.recall) for t in topics}
        lines = [line.strip() for line in shown(topic_list(statuses, topics, course)).splitlines()]
        rule = [line.startswith("─") for line in lines].index(True)  # under the column heads
        return [line for line in lines[rule + 1 :] if line]

    # Each titled group's title heads its topics.
    beta = rows("beta")
    assert [line.split()[0] for line in beta] == ["Building", "1", "Problems", "2"]
    assert (beta[0], beta[2]) == ("Building blocks", "Problems")
    assert "Caching" in beta[1] and "Design a link shortener" in beta[3]
    # A course whose groups have no titles lists its topics alone, as before.
    [alpha] = rows("alpha")
    assert alpha.split()[:3] == ["1", "Alpha", "basics"]


def test_printed_topics_head_each_course_with_its_title(two_courses):
    content = load_content(two_courses)
    statuses = {t.id: topic_status(t, {}, {}, {}, content.recall) for t in content.topics.values()}
    sections = [
        (course, list(course_topics(content, course.id).values()))
        for course in content.courses.values()
    ]

    text = shown(printed_topics(statuses, sections, several_courses=True))

    lines = [line.strip() for line in text.splitlines()]
    order = ["Alpha course", "Beta course", "Building blocks", "Problems"]
    assert [lines.index(title) for title in order] == sorted(lines.index(t) for t in order)
    assert "--course" in " ".join(text.split())
    one = shown(printed_topics(statuses, sections[:1], several_courses=False))
    assert one.splitlines()[0] == "Alpha course"
    assert "--course" not in one


def test_projects_show_the_brief_skills_and_stretch_goals(topic):
    text = shown(projects([topic]))
    assert "Rank your own notes" in text and "1 · Demo topic" in text
    assert "Write a script that ranks a folder of notes against a question." in text
    assert "Skills: ranking, text handling" in text
    assert "Stretch goals:" in text and "• Weigh rare words more" in text


LONG_ITEM = (
    "Estimates peak redirects, creation bursts, links stored over 10 years and the hot set, "
    "with stated assumptions about each of them"
)


def _wrapped_item(renderable, start: str) -> list[str]:
    """The lines of the bulleted item that begins with `start`, on an 80-column terminal."""
    console = Console(width=80, record=True, file=io.StringIO())
    console.print(renderable, crop=False)  # as RichUI prints
    lines = [line.rstrip() for line in console.export_text().splitlines()]
    assert max(len(line) for line in lines) <= 80
    first = next(n for n, line in enumerate(lines) if line.lstrip().startswith(f"• {start}"))
    item = [lines[first]]
    for line in lines[first + 1 :]:
        if not line.strip() or line.lstrip().startswith("•"):
            break
        item.append(line)
    return item


def test_a_design_checklist_item_wraps_under_its_text_not_its_bullet():
    prompt = DesignPrompt(
        id="dp-s05-url-shortener",
        prompt="Design a URL shortener.",
        checklist=[LONG_ITEM, "The API", "The data model"],
    )

    item = _wrapped_item(design_prompt(prompt), "Estimates")

    assert len(item) == 2
    assert item[0].startswith("  • Estimates")
    assert item[1].startswith("    ") and not item[1].startswith("     ")  # under "Estimates"
    assert " ".join(line.strip() for line in item) == f"• {LONG_ITEM}"
    assert "  • The API" in [line.rstrip() for line in shown(design_prompt(prompt)).splitlines()]


def test_a_long_word_in_a_checklist_item_stays_whole():
    address = "https://example.com/" + "y" * 100
    prompt = DesignPrompt(
        id="dp-s05-url-shortener",
        prompt="Design a URL shortener.",
        checklist=[f"Read {address} first", "The API", "The data model"],
    )

    lines = [line.rstrip() for line in _printed(design_prompt(prompt)).splitlines()]

    assert lines[lines.index("  • Read") + 1 : lines.index("  • Read") + 3] == [
        f"    {address}",  # whole, under the item's text
        "    first",
    ]
    assert "…" not in "".join(lines)


def test_a_stretch_goal_wraps_under_its_text_not_its_bullet(topic):
    project = topic.meta.project.model_copy(update={"stretch": [LONG_ITEM, "Weigh rare words"]})
    long = replace(topic, meta=topic.meta.model_copy(update={"project": project}))

    item = _wrapped_item(projects([long]), "Estimates")

    assert len(item) == 2
    assert item[0].startswith("    • Estimates")
    assert item[1].startswith("      ") and not item[1].startswith("       ")
    assert " ".join(line.strip() for line in item) == f"• {LONG_ITEM}"


def test_quiz_result_says_how_many_were_right():
    assert shown(quiz_result(4, 6)).strip() == "Quiz: 4 of 6 correct"


def test_test_results_show_each_topic_the_overall_score_and_the_weakest(two_topics):
    topics = two_topics.content.topics
    scores = {"t01-demo-topic": (2, 3), "t02-second-topic": (0, 3)}

    text = shown(results_screen(scores, ["t02-second-topic", "t01-demo-topic"], topics))

    lines = text.splitlines()
    assert "Test results" in lines[1]
    rows = [line.split() for line in lines if " topic " in line and "•" not in line]
    assert rows == [
        ["1", "Demo", "topic", "2", "of", "3"],
        ["2", "Second", "topic", "0", "of", "3"],
    ]
    assert "Overall: 2 of 6 correct (33%)" in text
    weakest = lines[lines.index("Weakest topics:") + 1 :]
    assert [line.strip() for line in weakest if line.strip()] == [
        "• 2 · Second topic (0 of 3)",
        "• 1 · Demo topic (2 of 3)",
    ]


def test_test_results_without_weak_topics_say_so(topic):
    text = shown(results_screen({topic.id: (3, 3)}, [], {topic.id: topic}))
    assert "Overall: 3 of 3 correct (100%)" in text
    assert "No weak topics in this test." in text and "Weakest" not in text


def test_test_results_fit_80_columns(topic):
    title = "A topic whose title goes on and on " * 4
    long = replace(topic, meta=topic.meta.model_copy(update={"title": title.strip()}))
    console = Console(width=80, record=True, file=io.StringIO())

    console.print(results_screen({topic.id: (1, 3)}, [topic.id], {topic.id: long}), crop=False)

    lines = console.export_text().splitlines()
    assert max(len(line) for line in lines) <= 80
    assert "Overall: 1 of 3 correct (33%)" in lines


@pytest.mark.parametrize(
    ("fits", "wide"),
    [
        *((char * MAX_FENCED_WIDTH, char * (MAX_FENCED_WIDTH + 1)) for char in "x─►▼"),
        # A tab is shown as four spaces, and a wide character takes two cells.
        ("\t" + "x" * (MAX_FENCED_WIDTH - 4), "\t" + "x" * (MAX_FENCED_WIDTH - 3)),
        ("漢" * (MAX_FENCED_WIDTH // 2), "漢" * (MAX_FENCED_WIDTH // 2) + "x"),
    ],
    ids=["x", "line", "arrow", "triangle", "tab", "two-cell"],
)
def test_fenced_line_limit_matches_reader(course_content, fits, wide):
    [topic] = load_content(course_content).topics.values()

    def read(line):
        """The page's lines as the reader prints them on an 80-column terminal, without the
        code block's padding."""
        console = Console(width=80, record=True, color_system=None, file=io.StringIO())
        page = f"# Title\n\n```text\n{line}\n```\n"
        RichUI(console).show(lesson_page(topic, 1, page))
        return [shown_line[1:].rstrip() for shown_line in console.export_text().splitlines()]

    assert fits.expandtabs(4) in read(fits)
    assert wide.expandtabs(4) not in read(wide)

    path = topic.pages[1]
    path.write_text(f"# Title\n\n```text\n{fits}\n```\n", encoding="utf-8")
    assert validate_content(course_content, run=False).problems == []
    path.write_text(f"# Title\n\n```text\n{wide}\n```\n", encoding="utf-8")
    [problem] = validate_content(course_content, run=False).problems
    assert f"is {MAX_FENCED_WIDTH + 1} cells wide" in problem
