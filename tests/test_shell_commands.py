import re
from datetime import datetime
from pathlib import Path

import pytest
from fakes import AnsweringUI, FakeUI

from aep import render, services
from aep.content import visible_content
from aep.errors import AEPError, Cancelled
from aep.services import open_exercise
from aep.shell.commands import COMMANDS, Command, Quit, dispatch, parse_args, parse_ask_line
from aep.workspace import solution_path

SOLVED_ADD = "def add(a, b):\n    return a + b\n"
ALL_RIGHT = ["[1,2]", "O(1)"]  # the output and short questions, after choice 0


def write_solution(ctx, code, exercise_id="py-99-demo"):
    solution_path(ctx.workspace_root, exercise_id).write_text(code)


def register(monkeypatch, name, handler):
    monkeypatch.setitem(COMMANDS, name, Command(name, f"The {name} command.", f"/{name}", handler))


def test_slash_command_runs_handler(ctx):
    dispatch(ctx, "/stats")
    assert "Solved without AI" in ctx.ui.text


def test_command_names_ignore_case(ctx):
    dispatch(ctx, "/STATS")
    assert "Solved without AI" in ctx.ui.text


def test_unknown_command_suggests_closest(ctx):
    dispatch(ctx, "/stat")
    assert "Unknown command /stat. Did you mean /stats?" in ctx.ui.text


def test_unknown_command_without_a_close_match(ctx):
    dispatch(ctx, "/zzzz")
    assert "Unknown command /zzzz. Type /help for commands." in ctx.ui.text


@pytest.mark.parametrize("line", ["", "   ", "\t"])
def test_a_blank_line_does_nothing(ctx, line):
    dispatch(ctx, line)
    assert ctx.ui.output == []


def test_plain_text_without_ask_points_to_help(ctx, monkeypatch):
    monkeypatch.delitem(COMMANDS, "ask")
    dispatch(ctx, "what's a heap?")
    assert ctx.ui.text.strip() == "Type /help for commands."


def test_plain_text_goes_to_ask_once_it_is_registered(ctx, monkeypatch):
    calls = []
    register(monkeypatch, "ask", lambda ctx, args, opts: calls.append((args, opts)))

    dispatch(ctx, "  what's a heap?  ")

    assert calls == [(["what's a heap?"], {})]  # the whole line, not split like shell words


def test_errors_are_shown_not_raised(ctx):
    dispatch(ctx, "/check")
    assert "No exercise is open" in ctx.ui.text
    assert "Run /next." in ctx.ui.text and "practice next" not in ctx.ui.text


def test_quit_raises(ctx):
    with pytest.raises(Quit):
        dispatch(ctx, "/quit")


def test_parse_args():
    assert parse_args("--track algorithms --level medium x") == (
        ["x"],
        {"track": "algorithms", "level": "medium"},
    )


def test_parse_args_flags_quotes_and_equals():
    assert parse_args('--web "two words" --id=py-99-demo --last') == (
        [],
        {"web": "two words", "id": "py-99-demo", "last": True},
    )
    assert parse_args("--web --count 3 topic") == (["topic"], {"web": True, "count": "3"})
    assert parse_args("") == ([], {})


def test_parse_args_rejects_an_unclosed_quote():
    with pytest.raises(AEPError, match="No closing quotation"):
        parse_args('"open')


def test_an_unclosed_quote_is_shown_not_raised(ctx):
    dispatch(ctx, '/next --track "algo')
    assert "No closing quotation" in ctx.ui.text


def test_ctrl_c_inside_a_command_returns_to_the_prompt(ctx):
    class InterruptedUI(FakeUI):
        def choose(self, question, options, *, default=None):
            raise KeyboardInterrupt

    ctx.ui = InterruptedUI()

    dispatch(ctx, "/recall")

    assert ctx.ui.output[-1].strip() == "(cancelled)"


def test_ctrl_d_at_a_question_returns_to_the_prompt(ctx, monkeypatch):
    def end_of_input(ctx, args, opts):
        raise EOFError

    register(monkeypatch, "slow", end_of_input)

    dispatch(ctx, "/slow")

    assert ctx.ui.text.strip() == "(cancelled)"


def test_cancelled_is_silent_because_the_ui_already_said_so(ctx, monkeypatch):
    def cancel(ctx, args, opts):
        raise Cancelled("Cancelled.")

    register(monkeypatch, "slow", cancel)

    dispatch(ctx, "/slow")

    assert ctx.ui.output == []


def test_an_unexpected_error_is_shown_and_the_shell_goes_on(ctx, monkeypatch):
    def broken(ctx, args, opts):
        raise RuntimeError("database is locked")

    register(monkeypatch, "broken", broken)

    dispatch(ctx, "/broken")
    dispatch(ctx, "/stats")

    first_line, where = ctx.ui.output[0].splitlines()
    assert first_line == "Something went wrong: RuntimeError: database is locked"
    assert (
        where.strip() == f"at test_shell_commands.py:{broken.__code__.co_firstlineno + 1} in broken"
    )
    assert "Solved without AI" in ctx.ui.output[1]


def test_an_unexpected_error_without_a_message(ctx, monkeypatch):
    def broken(ctx, args, opts):
        raise KeyError

    register(monkeypatch, "broken", broken)

    dispatch(ctx, "/broken")

    assert ctx.ui.text.splitlines()[0] == "Something went wrong: KeyError"


def test_unknown_option_shows_the_usage(ctx):
    dispatch(ctx, "/next --colour red")
    assert "/next has no option --colour." in ctx.ui.text
    assert "Usage: /next [--track T] [--level L] [--id ID]" in ctx.ui.text


def test_too_many_arguments_shows_the_usage(ctx):
    dispatch(ctx, "/check py-99-demo py-99-double")
    assert "Too many arguments for /check." in ctx.ui.text
    assert "Usage: /check [ID]" in ctx.ui.text


def test_an_option_without_its_value_is_an_error(ctx):
    dispatch(ctx, "/next --track")
    assert "--track needs a value." in ctx.ui.text


def test_next_opens_the_exercise_and_shows_its_card(ctx):
    dispatch(ctx, "/next")
    assert "[py-99-demo] Add two numbers" in ctx.ui.text
    assert "hints locked" in ctx.ui.text
    assert ctx.progress.current_exercise() == "py-99-demo"


def test_next_by_id(ctx):
    dispatch(ctx, "/next --id py-99-double")
    assert "[py-99-double] Double a number" in ctx.ui.text


@pytest.mark.parametrize("command", ["next", "recall"])
def test_a_hidden_courses_track_is_unknown(both_courses, command):
    both_courses.content = visible_content(both_courses.content, show_drafts=False)

    dispatch(both_courses, f"/{command} --track system-design")

    assert "Unknown track 'system-design'." in both_courses.ui.text
    assert both_courses.ui.text.count("system-design") == 1  # the hint doesn't name it


def test_next_rejects_an_unknown_track(ctx):
    dispatch(ctx, "/next --track cooking")
    assert "Unknown track 'cooking'." in ctx.ui.text and "Choose one of:" in ctx.ui.text


def test_next_with_nothing_left(ctx):
    dispatch(ctx, "/next --level hard")
    assert "No unsolved exercise matches that track and level." in ctx.ui.text


def test_next_with_every_drill_solved_points_to_the_course(course_ctx):
    open_exercise(course_ctx, exercise_id="py-99-demo")
    write_solution(course_ctx, SOLVED_ADD)
    dispatch(course_ctx, "/check")

    dispatch(course_ctx, "/next")

    assert course_ctx.ui.text.splitlines()[-2:] == [
        "You've solved every drill exercise. Nice work!",
        "The courses have more: /course",
    ]


def test_check_says_hint_unlocked_in_shell_words(ctx):
    open_exercise(ctx)
    write_solution(ctx, "def add(a, b):\n    return a - b\n")

    dispatch(ctx, "/check")

    assert "tests failing" in ctx.ui.text
    assert "/hint unlocked" in ctx.ui.text.splitlines()
    assert "practice hint" not in ctx.ui.text


def test_check_shows_the_time_left_in_a_session(ctx):
    ctx.session_started, ctx.session_minutes = datetime.now().astimezone(), 30
    open_exercise(ctx)
    write_solution(ctx, SOLVED_ADD)

    dispatch(ctx, "/check")

    assert "✓ All 2 tests passed — solved without AI" in ctx.ui.text
    assert "min left — /next for another" in ctx.ui.text


def test_check_by_id(ctx):
    open_exercise(ctx, exercise_id="py-99-double")
    dispatch(ctx, "/check py-99-double")
    assert "2 of 2 tests failing" in ctx.ui.text


def test_recall_runs_a_round(ctx):
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)

    dispatch(ctx, "/recall --track python --count 3")

    assert ctx.ui.text.count("✓ Correct") == 3


@pytest.mark.parametrize("count", ["0", "-1", "three"])
def test_recall_rejects_a_bad_count(ctx, count):
    dispatch(ctx, f"/recall --count {count}")
    assert f"Invalid value for --count: {count!r}." in ctx.ui.text
    assert "Use a whole number, 1 or more." in ctx.ui.text


def test_recall_rejects_an_unknown_track(ctx):
    dispatch(ctx, "/recall --track cooking")
    assert "Unknown track 'cooking'." in ctx.ui.text


def test_session_runs_the_warm_up_then_opens_an_exercise(ctx):
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)

    dispatch(ctx, "/session --minutes 20")

    assert "[py-99-demo] Add two numbers" in ctx.ui.output[-1]
    assert ctx.session_minutes == 20


def test_session_rejects_bad_minutes(ctx):
    dispatch(ctx, "/session --minutes 0")
    assert "Invalid value for --minutes: '0'." in ctx.ui.text


def test_learn_finds_resources(ctx):
    dispatch(ctx, "/learn python")
    assert "The Python Tutorial" in ctx.ui.text


def test_learn_takes_several_words(ctx):
    dispatch(ctx, "/learn data structures")
    assert "Learn Data Structures and Algorithms in Python" in ctx.ui.text


def test_learn_takes_the_topic_as_typed(ctx):
    dispatch(ctx, "/learn Dijkstra's algorithm")
    assert 'No resources match "Dijkstra\'s algorithm".' in ctx.ui.text


def test_learn_needs_a_topic(ctx):
    dispatch(ctx, "/learn")
    assert "/learn needs a topic." in ctx.ui.text and "Usage: /learn TOPIC" in ctx.ui.text


def test_solution_is_locked_until_solved(ctx):
    open_exercise(ctx)
    dispatch(ctx, "/solution")
    assert "The reference opens after you solve it" in ctx.ui.text


def test_solution_after_solving(ctx):
    open_exercise(ctx)
    write_solution(ctx, SOLVED_ADD)
    dispatch(ctx, "/check")

    dispatch(ctx, "/solution py-99-demo")

    assert "return a + b" in ctx.ui.output[-1]


def test_solution_with_nothing_open_uses_shell_wording(ctx):
    dispatch(ctx, "/solution")
    assert "No exercise is open." in ctx.ui.text and "Run /next." in ctx.ui.text


def test_help_lists_every_command_with_summary_and_usage(ctx):
    dispatch(ctx, "/help")
    for command in COMMANDS.values():
        assert command.summary in ctx.ui.text
        assert command.usage in ctx.ui.text


def test_core_commands_are_registered():
    expected = {"session", "next", "check", "recall", "stats", "learn", "solution", "help", "quit"}
    assert expected <= set(COMMANDS)
    assert all(name == command.name for name, command in COMMANDS.items())


# --- Errors in the shell's words ------------------------------------------------------------


def test_errors_name_the_shells_own_commands(ctx, monkeypatch):
    def fail(ctx, args, opts):
        raise AEPError(
            "No workspace for py-99-demo yet. Run `practice next --id py-99-demo`.",
            hint="`practice solution` shows it, and `practice check` runs it.",
        )

    register(monkeypatch, "broken", fail)

    dispatch(ctx, "/broken")

    assert "Run `/next --id py-99-demo`." in ctx.ui.text
    assert "`/solution` shows it, and `/check` runs it." in ctx.ui.text
    assert "practice" not in ctx.ui.text


def test_commands_the_shell_lacks_keep_their_cli_names(ctx, monkeypatch):
    def fail(ctx, args, opts):
        raise AEPError(
            "RESOURCES.md is out of date: run `practice dev resources`.",
            hint="Run `practice setup`, or set ANTHROPIC_API_KEY.",
        )

    register(monkeypatch, "broken", fail)

    dispatch(ctx, "/broken")

    assert "run `practice dev resources`." in ctx.ui.text
    assert "Run `practice setup`, or set ANTHROPIC_API_KEY." in ctx.ui.text


def test_checking_an_exercise_never_opened_points_to_next(ctx):
    dispatch(ctx, "/check py-99-double")
    assert "Run `/next --id py-99-double`." in ctx.ui.text


# --- /hint ----------------------------------------------------------------------------------


def make_failed_attempt(ctx):
    open_exercise(ctx)
    write_solution(ctx, "def add(a, b):\n    return a - b\n")
    dispatch(ctx, "/check")
    ctx.ui.output.clear()


def test_hint_shows_the_next_hint(make_ai_ctx):
    ai_ctx = make_ai_ctx(["What does `-` do?"])
    make_failed_attempt(ai_ctx)

    dispatch(ai_ctx, "/hint")

    assert "Hint 1 of 3" in ai_ctx.ui.text and "What does - do?" in ai_ctx.ui.text
    assert [kind for kind, _ in ai_ctx.progress.help_events("py-99-demo")] == ["hint1"]


def test_hint_by_id_follows_that_exercise(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Nudge."])
    make_failed_attempt(ai_ctx)
    ai_ctx.watch_id = None

    dispatch(ai_ctx, "/hint py-99-demo")

    assert "Nudge." in ai_ctx.ui.text and ai_ctx.watch_id == "py-99-demo"


def test_hint_holds_the_check_lock_throughout(ctx, monkeypatch):
    held = []
    monkeypatch.setattr(
        services, "hint", lambda ctx, exercise_id: held.append(ctx.check_lock.locked()) or ""
    )
    open_exercise(ctx)

    dispatch(ctx, "/hint")

    assert held == [True] and not ctx.check_lock.locked()


def test_hint_while_locked_says_so(ctx):
    open_exercise(ctx)
    dispatch(ctx, "/hint")
    assert "Hints unlock after you change the code and run a check that fails." in ctx.ui.text


def test_hint_with_nothing_open_uses_shell_wording(ctx):
    dispatch(ctx, "/hint")
    assert "No exercise is open." in ctx.ui.text and "Run /next." in ctx.ui.text


def test_hint_after_all_three_names_solution_in_shell_words(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    make_failed_attempt(ai_ctx)
    for kind in ("hint1", "hint2", "hint3"):
        ai_ctx.progress.record_help("py-99-demo", kind)

    dispatch(ai_ctx, "/hint")

    assert "You've used all three hints." in ai_ctx.ui.text
    assert "`/solution` shows the reference." in ai_ctx.ui.text


def test_hint_without_setup_names_practice_setup(ctx):
    make_failed_attempt(ctx)
    dispatch(ctx, "/hint")
    assert "AI isn't set up yet." in ctx.ui.text and "Run `practice setup`." in ctx.ui.text


def test_hint_takes_at_most_one_id(ctx):
    dispatch(ctx, "/hint a b")
    assert "Too many arguments for /hint." in ctx.ui.text and "Usage: /hint [ID]" in ctx.ui.text


# --- /ask's line -----------------------------------------------------------------------------


def test_parse_ask_line_keeps_the_question_as_typed():
    assert parse_ask_line("""what's a "heap"?""") == ("""what's a "heap"?""", [], False)


def test_parse_ask_line_finds_options_anywhere(tmp_path):
    line = "--web why does  this fail? --image a.png --pdf 'my notes.pdf' --image \"b c.png\" now"
    question, files, web = parse_ask_line(line)
    assert question == "why does  this fail? now"
    assert files == [Path("a.png"), Path("my notes.pdf"), Path("b c.png")]
    assert web


def test_parse_ask_line_only_takes_whole_words():
    assert parse_ask_line("is --website or x--web or --web=1 an option?") == (
        "is --website or x--web or --web=1 an option?",
        [],
        False,
    )


def test_parse_ask_line_expands_the_home_folder():
    _, files, _ = parse_ask_line("what? --pdf ~/notes.pdf")
    assert files == [Path.home() / "notes.pdf"]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("what? --image", "--image needs a file."),
        ("what? --pdf --web", "--pdf needs a file."),
        ('what? --image "a b', "Can't read that: No closing quotation."),
    ],
)
def test_parse_ask_line_errors(line, message):
    with pytest.raises(AEPError, match=re.escape(message)):
        parse_ask_line(line)


def test_ask_needs_a_question(ctx):
    dispatch(ctx, "/ask --web")
    assert "/ask needs a question." in ctx.ui.text
    assert "Usage: /ask QUESTION [--web] [--image F] [--pdf F]" in ctx.ui.text


def test_ask_and_model_are_registered():
    assert {"ask", "model"} <= set(COMMANDS)
    assert COMMANDS["ask"].raw and COMMANDS["learn"].raw and not COMMANDS["next"].raw


# --- /course ---------------------------------------------------------------------------------

# Choices by their place: on a first page, in the course menu, and on the last page.
BACK_TO_MENU_FROM_PAGE_1, LEAVE, OPEN_EXERCISE = 2, 4, 1  # after "Write a design"
T1, T2 = "t01-demo-topic", "t02-second-topic"
COURSE_USAGE = "Usage: /course [TOPIC] [--course C] [--test]"


@pytest.mark.parametrize("ref", ["2", "02", "second-topic", "t02-second-topic", "Second-Topic"])
def test_course_topic_by_number_and_slug(two_topics, ref):
    two_topics.ui = FakeUI(choices=[BACK_TO_MENU_FROM_PAGE_1, LEAVE])

    dispatch(two_topics, f"/course {ref}")

    assert "2 · Second topic · page 1 of 3" in two_topics.ui.text
    assert "Sorting" in two_topics.ui.text


def test_unknown_topic_suggests(course_ctx):
    dispatch(course_ctx, "/course demo-topik")

    assert "There is no course topic called 'demo-topik'." in course_ctx.ui.text
    assert "Did you mean t01-demo-topic?" in course_ctx.ui.text
    assert course_ctx.ui.asked == []


def test_projects_list_every_topic(two_topics):
    dispatch(two_topics, "/course --projects")

    text = two_topics.ui.text
    assert "Rank your own notes" in text and "Sort a reading list" in text
    assert text.count("Write a script that ranks a folder of notes against a question.") == 2
    assert two_topics.ui.asked == []


@pytest.mark.parametrize("line", ["/course --projects 2", "/course 2 --projects"])
def test_course_projects_for_one_topic(two_topics, line):
    dispatch(two_topics, line)
    assert "Sort a reading list" in two_topics.ui.text
    assert "Rank your own notes" not in two_topics.ui.text


def test_help_and_welcome_mention_courses(ctx):
    dispatch(ctx, "/help")
    assert "/course [TOPIC] [--course C] [--test]" in ctx.ui.text
    assert "The courses, a page at a time." in ctx.ui.text
    assert "/learn TOPIC" in ctx.ui.text  # still lists resources

    ctx.ui.show(render.banner(services.get_stats(ctx)))  # the shell's welcome
    assert "Type /course for the courses, or /help for every command." in ctx.ui.output[-1]


def test_course_opens_the_menu(course_ctx):
    course_ctx.ui = FakeUI(choices=[LEAVE])
    dispatch(course_ctx, "/course")
    assert course_ctx.ui.asked[0][1] == "AI engineering"
    assert course_ctx.ui.output == []  # leaving the course goes quietly back to the prompt


def test_course_points_the_save_watcher_at_the_exercise_it_opens(course_ctx):
    course_ctx.ui = FakeUI(choices=[0, 0, OPEN_EXERCISE])  # Next, Next, then the exercise

    dispatch(course_ctx, "/course 1")

    assert "[ai-99-demo] Count shared words" in course_ctx.ui.text
    assert course_ctx.watch_id == "ai-99-demo"


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("/course --quiz", "/course has no option --quiz."),
        ("/course 1 2", "Too many arguments for /course."),
    ],
)
def test_course_rejects_what_it_does_not_take(course_ctx, line, message):
    dispatch(course_ctx, line)
    assert message in course_ctx.ui.text
    assert COURSE_USAGE in course_ctx.ui.text


def test_course_without_topics_says_so(ctx):
    dispatch(ctx, "/course")
    assert ctx.ui.text.strip() == "No course has topics yet."


def test_course_test_is_full_unless_quick(two_quizzed_topics):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])  # back to the menu, leave

    dispatch(ctx, "/course --test")

    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])
    dispatch(ctx, "/course --quick --test")

    quick, full = ctx.progress.course_tests()  # newest first
    assert (full.kind, full.scores) == ("full", {T1: (3, 3), T2: (3, 3)})
    assert (quick.kind, quick.scores) == ("quick", {T1: (1, 1), T2: (1, 1)})
    assert "Test results" in ctx.ui.text


@pytest.mark.parametrize(
    "line", ["/course --test --topics 2", "/course --topics=t02-second-topic --test"]
)
def test_course_test_of_some_topics(two_quizzed_topics, line):
    ctx = two_quizzed_topics
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])

    dispatch(ctx, line)

    [record] = ctx.progress.course_tests()
    assert record.scores == {T2: (3, 3)}


def test_course_test_then_a_lesson_points_the_watcher_at_its_exercise(course_ctx):
    # Every answer missed: the results offer the demo topic's lesson.
    course_ctx.ui = AnsweringUI(
        course_ctx.content.recall, wrong={T1}, choices=[0, 0, 0, OPEN_EXERCISE]
    )

    dispatch(course_ctx, "/course --test --quick")

    assert ("choose", "What next?", ["Start: 1 · Demo topic", "Back to the course menu"]) in (
        course_ctx.ui.asked
    )
    assert course_ctx.watch_id == "ai-99-demo"


TEST_USAGE = "Use `/course --test [--quick] [--topics LIST] [--course C]`."


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("/course --quick", "--quick goes with --test."),
        ("/course --topics 1", "--topics goes with --test."),
        ("/course 1 --quick", "--quick goes with --test."),
        ("/course --test 1", "--test takes no TOPIC and no --projects."),
        ("/course 1 --test", "--test takes no TOPIC and no --projects."),
        ("/course --test --projects", "--test takes no TOPIC and no --projects."),
        ("/course --topics=", "--topics goes with --test."),
        ("/course --test --topics=", "No topic was named."),
        ('/course --test --topics ""', "No topic was named."),
        ('/course --test --topics " , "', "No topic was named."),
    ],
)
def test_course_test_options_that_do_not_go_together(course_ctx, line, message):
    dispatch(course_ctx, line)

    assert message in course_ctx.ui.text
    assert TEST_USAGE in course_ctx.ui.text  # in the shell's words, not `practice course`
    assert course_ctx.ui.asked == []
    assert course_ctx.progress.course_tests() == []


def test_ctrl_c_part_way_through_a_test_returns_to_the_prompt(course_ctx):
    class StoppedAtTheSecondAnswer(AnsweringUI):
        def ask_text(self, prompt):
            if [kind for kind, _, _ in self.asked].count("ask_text") == 1:
                raise KeyboardInterrupt
            return super().ask_text(prompt)

    course_ctx.ui = StoppedAtTheSecondAnswer(course_ctx.content.recall)

    dispatch(course_ctx, "/course --test")

    assert course_ctx.ui.output[-1].strip() == "(cancelled)"
    assert len(course_ctx.progress.recall_cards()) == 1  # the first answer stays on its card
    assert course_ctx.progress.course_tests() == []


def test_course_test_topics_need_a_value(course_ctx):
    dispatch(course_ctx, "/course --test --topics")
    assert "--topics needs a value." in course_ctx.ui.text
    assert course_ctx.ui.asked == []


# --- /course with more than one course ------------------------------------------------------

# The beta course menu after its first choice (Start, Continue or Review).
BETA_MENU = ["Learn a topic", "Test your beta skills", "Project ideas", "Leave the course"]


def test_prefixed_number_opens_other_course(both_courses):
    ctx = both_courses
    ctx.ui = FakeUI(choices=[BACK_TO_MENU_FROM_PAGE_1, LEAVE])

    dispatch(ctx, "/course s2")

    assert "2 · Design a link shortener · page 1 of 5" in ctx.ui.text
    # Back to the menu of the topic's course, not the picker, carrying on in that course.
    _, title, menu = ctx.ui.asked[1]
    assert (title, menu) == ("Beta course", ["Continue: 1 · Caching (page 1 of 3)", *BETA_MENU])
    assert ctx.progress.pages_read() == {"s02-link-shortener": {"01-the-brief.md"}}

    # With --course naming another course, it is refused.
    ctx.ui = FakeUI()
    dispatch(ctx, "/course s1 --course alpha")
    assert "s01-caching is in Beta course, not Alpha course." in ctx.ui.text
    assert ctx.ui.asked == []


def test_course_option_names_the_course(both_courses):
    ctx = both_courses

    # A number: the course's topic, by its id or its title in any case.
    for line, page, back in (
        # Caching has no design prompt, so "Back" is its second choice.
        ("/course 1 --course beta", "1 · Caching · page 1 of 3", 1),
        (
            '/course --course "BETA course" 2',
            "2 · Design a link shortener · page 1 of 5",
            BACK_TO_MENU_FROM_PAGE_1,
        ),
    ):
        ctx.ui = FakeUI(choices=[back, LEAVE])
        dispatch(ctx, line)
        assert page in ctx.ui.text
        assert ctx.ui.asked[1][1] == "Beta course"

    # Alone, it opens that course's menu, without the picker.
    ctx.ui = FakeUI(choices=[LEAVE])
    dispatch(ctx, "/course --course beta")
    [(_, title, menu)] = ctx.ui.asked
    assert (title, menu[1:]) == ("Beta course", BETA_MENU)

    # --projects: that course's ideas only.
    ctx.ui = FakeUI()
    dispatch(ctx, "/course --projects --course beta")
    text = ctx.ui.text
    assert "Measure a cache" in text and "Shorten your own links" in text
    assert "Count the words in your notes" not in text

    # --test: every topic of that course, stored as its test.
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])  # back to the menu, leave
    dispatch(ctx, "/course --test --quick --course beta")
    [record] = ctx.progress.course_tests()
    assert record.course == "beta"
    assert set(record.scores) == {"s01-caching", "s02-link-shortener"}

    # An unknown course suggests one, before anything is asked.
    ctx.ui = FakeUI()
    dispatch(ctx, "/course --test --course bta")
    assert "There is no course called 'bta'." in ctx.ui.text
    assert "Did you mean beta?" in ctx.ui.text
    assert ctx.ui.asked == []

    # A hidden draft course is unknown.
    ctx.content = visible_content(ctx.content, show_drafts=False)
    ctx.ui = FakeUI()
    dispatch(ctx, "/course --course beta")
    assert "There is no course called 'beta'." in ctx.ui.text
    assert ctx.ui.asked == []


def test_course_test_of_numbered_topics_in_a_named_course(both_courses):
    ctx = both_courses
    ctx.ui = AnsweringUI(ctx.content.recall, choices=[0, LEAVE])  # back to the menu, leave

    dispatch(ctx, "/course --test --quick --topics 1 --course beta")

    [record] = ctx.progress.course_tests()
    assert (record.course, list(record.scores)) == ("beta", ["s01-caching"])


def test_course_option_needs_a_value(both_courses):
    dispatch(both_courses, "/course --course")
    assert "--course needs a value." in both_courses.ui.text
    assert COURSE_USAGE in both_courses.ui.text
