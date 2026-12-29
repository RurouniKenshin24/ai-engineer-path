import getpass
import shutil
import sys

import pytest
import yaml
from fakes import FakeProvider, FakeUI
from typer.main import get_command
from typer.testing import CliRunner

from aep import cli
from aep.ai import factory
from aep.ai.capabilities import DEFAULT_MODELS
from aep.ai.keys import KEYRING_SERVICE
from aep.app import build_context
from aep.cli import app
from aep.config import AppConfig, config_path, save_config
from aep.errors import AEPError
from aep.paths import data_dir
from aep.progress import Progress
from aep.shell.commands import dispatch
from aep.ui import RichUI


def run(*args):
    return CliRunner().invoke(app, list(args))


def test_cli_next_then_check(cli_env):
    r = CliRunner().invoke(app, ["next"])
    assert r.exit_code == 0 and "py-99-demo" in r.output
    r = CliRunner().invoke(app, ["check"])
    assert r.exit_code == 1 and "tests failing" in r.output


def test_cli_next_shows_the_exercise_card(cli_env, monkeypatch):
    monkeypatch.chdir(cli_env.parent)
    r = run("next")
    assert "[py-99-demo] Add two numbers   (easy, ~5 min, no AI yet)" in r.output
    assert "edit: workspace/py-99-demo/solution.py" in r.output
    assert "hints locked" in r.output


def test_cli_check_exits_0_when_every_test_passes(cli_env, fixture_content):
    run("next", "--id", "py-99-double")
    reference = fixture_content / "exercises/python/py-99-double/reference.py"
    (cli_env / "py-99-double" / "solution.py").write_text(reference.read_text())

    r = run("check")

    assert r.exit_code == 0, r.output
    assert "✓ All 2 tests passed — solved without AI" in r.output


def test_cli_check_shows_what_the_first_failing_test_printed(cli_env):
    run("next")
    solution = 'def add(a, b):\n    print("got", a, b)\n    return a + b if a > 0 else 0\n'
    (cli_env / "py-99-demo" / "solution.py").write_text(solution)

    r = run("check")

    assert r.exit_code == 1 and "1 of 2 tests failing: test_adds_a_negative_number" in r.output
    assert "Your output:\ngot -4 1\n" in r.output
    assert "got 2 3" not in r.output  # printed by the passing test


def test_cli_check_by_id(cli_env):
    run("next")
    r = run("check", "py-99-demo")
    assert r.exit_code == 1 and "2 of 2 tests failing" in r.output


def test_cli_errors_have_no_traceback(cli_env):
    r = CliRunner().invoke(app, ["check"])
    assert r.exit_code == 1 and "practice next" in r.output and "Traceback" not in r.output
    assert "No exercise is open." in r.output


def test_cli_errors_from_sub_apps_have_no_traceback(cli_env, monkeypatch):
    def fail(*args, **kwargs):
        raise AEPError("Something is off.", hint="Try again.")

    monkeypatch.setattr(cli, "validate_content", fail)
    r = run("dev", "validate")
    assert r.exit_code == 1 and isinstance(r.exception, SystemExit)  # handled, not uncaught
    assert "Something is off.\nTry again." in r.output and "Traceback" not in r.output


# --- practice setup --------------------------------------------------------------------------

SETUP_KEY = "sk-ant-api03-" + "C" * 40


@pytest.mark.parametrize(
    ("text", "env"),
    [
        ("provider = [", {}),
        ('provider = "litellm"\nmodel = "m"\n', {}),
        ('provider = "litellm"\nbase_url = "http://localhost:4000"\n', {}),
        ('provider = "cohere"\n', {}),
        ("", {"AEP_PROVIDER": "cohere"}),
    ],
    ids=["unparsable", "no-base-url", "no-model", "unknown-provider", "unknown-env-provider"],
)
def test_cli_setup_runs_when_the_config_is_broken(cli_env, monkeypatch, memory_keyring, text, env):
    config_path().parent.mkdir(parents=True)
    config_path().write_text(text)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: SETUP_KEY)
    tested = []
    monkeypatch.setattr(cli, "default_test_call", lambda cfg: tested.append(cfg) or "OK")

    r = CliRunner().invoke(app, ["setup"], input="1\n\n")

    assert r.exit_code == 0, r.output
    assert tested == [AppConfig("anthropic", DEFAULT_MODELS["anthropic"])]  # Enter took it
    assert "Which model?" in r.output and "Your choice (2):" in r.output
    assert "Connected to Claude (Anthropic)" in r.output and SETUP_KEY not in r.output
    assert 'provider = "anthropic"' in config_path().read_text()
    assert memory_keyring.get_password(KEYRING_SERVICE, "anthropic") == SETUP_KEY


def test_cli_setup_reports_a_missing_library(cli_env, monkeypatch):
    monkeypatch.setattr(getpass, "getpass", lambda prompt: SETUP_KEY)
    monkeypatch.setitem(sys.modules, "anthropic", None)

    r = CliRunner().invoke(app, ["setup"], input="1\n\n")

    assert r.exit_code == 0, r.output  # the config and key are saved
    assert "Run: uv sync --extra anthropic" in r.output and "Traceback" not in r.output


def test_cli_without_a_content_folder_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("AEP_CONTENT_DIR", str(tmp_path / "nowhere"))
    r = run("next")
    assert r.exit_code == 1 and isinstance(r.exception, SystemExit)
    assert f"Content folder not found: {tmp_path / 'nowhere'}" in r.output


@pytest.mark.parametrize(("option", "value"), [("--track", "cooking"), ("--level", "extreme")])
def test_cli_next_rejects_unknown_choices(cli_env, option, value):
    r = run("next", option, value)
    code, message = (1, "Unknown track") if option == "--track" else (2, "Invalid value")
    assert r.exit_code == code and message in r.output


def test_cli_next_rejects_an_unknown_track_beside_an_id(cli_env):
    r = run("next", "--id", "py-99-demo", "--track", "cooking")
    assert r.exit_code == 1 and "Unknown track 'cooking'." in r.output


@pytest.mark.parametrize("show_drafts", [False, True])
@pytest.mark.parametrize("command", ["next", "recall"])
def test_track_help_names_no_course_of_its_own_draft(
    two_courses, monkeypatch, command, show_drafts
):
    if show_drafts:
        monkeypatch.setenv("AEP_SHOW_DRAFTS", "1")
    monkeypatch.setenv("COLUMNS", "200")  # so that no track name is split over two lines

    r = run(command, "--help")

    assert r.exit_code == 0, r.output
    assert "TRACK" in r.output and "algorithms" in r.output
    assert "system-design" not in r.output


@pytest.mark.parametrize(
    ("command", "shown"),
    [
        ("next", "python, practical, algorithms, ai."),
        ("recall", "python, algorithms, ai-engineering."),
    ],
)
def test_a_hidden_courses_track_is_unknown(two_courses, tmp_path, monkeypatch, command, shown):
    monkeypatch.setenv("AEP_WORKSPACE_DIR", str(tmp_path / "workspace"))

    r = run(command, "--track", "system-design")

    assert r.exit_code == 1, r.output
    assert "Unknown track 'system-design'." in r.output
    assert f"Choose one of: {shown}" in " ".join(r.output.split())


def test_a_shown_drafts_track_is_accepted(two_courses, tmp_path, monkeypatch):
    monkeypatch.setenv("AEP_WORKSPACE_DIR", str(tmp_path / "workspace"))
    monkeypatch.setenv("AEP_SHOW_DRAFTS", "1")

    r = run("next", "--track", "system-design")
    assert r.exit_code == 0 and "sd-99-cache" in r.output, r.output
    r = CliRunner().invoke(app, ["recall", "--track", "system-design", "--count", "1"], input="1\n")
    assert r.exit_code == 0 and "Unknown track" not in r.output, r.output


def test_cli_next_with_nothing_left_says_so(cli_env):
    r = run("next", "--level", "hard")
    assert r.exit_code == 0
    assert "No unsolved exercise matches" in r.output


def test_cli_next_with_every_drill_solved_points_to_the_course(course_content, tmp_path):
    run("next", "--id", "py-99-demo")
    reference = course_content / "exercises/python/py-99-demo/reference.py"
    (tmp_path / "workspace/py-99-demo/solution.py").write_text(reference.read_text())
    checked = run("check")
    assert "finished every drill exercise" in checked.output
    assert "The courses have more: `practice course`" in checked.output

    r = run("next")

    assert r.exit_code == 0, r.output
    assert r.output.splitlines()[-2:] == [
        "You've solved every drill exercise. Nice work!",
        "The courses have more: `practice course`",
    ]


def test_cli_stats(cli_env):
    r = run("stats")
    assert r.exit_code == 0
    assert "Solved without AI: 0   With help: 0   Streak: 0 days" in r.output


def test_cli_solution_is_locked_until_solved(cli_env):
    run("next")
    r = run("solution")
    assert r.exit_code == 1 and "Traceback" not in r.output
    assert "The reference opens after you solve it or use the walkthrough hint." in r.output


def test_cli_solution_after_solving(cli_env, fixture_content):
    run("next")
    (cli_env / "py-99-demo" / "solution.py").write_text("def add(a, b):\n    return a + b\n")
    run("check")
    r = run("solution", "py-99-demo")
    assert r.exit_code == 0 and "return a + b" in r.output


# --- practice hint ---------------------------------------------------------------------------


def fail_a_changed_attempt(workspace):
    run("next")
    (workspace / "py-99-demo" / "solution.py").write_text("def add(a, b):\n    return a - b\n")
    r = run("check")
    assert "Hints unlocked: run `practice hint`" in r.output


def test_cli_hint_without_setup_explains_fix(cli_env):
    fail_a_changed_attempt(cli_env)

    r = run("hint")

    assert r.exit_code == 1 and isinstance(r.exception, SystemExit)
    assert "AI isn't set up yet.\nRun `practice setup`." in r.output
    assert "Traceback" not in r.output


def test_cli_hint_while_locked(cli_env):
    run("next")
    r = run("hint")
    assert r.exit_code == 1
    assert "Hints unlock after you change the code and run a check that fails." in r.output


def test_cli_hint_asks_consent_then_shows_the_hint(cli_env, monkeypatch):
    fail_a_changed_attempt(cli_env)
    save_config(AppConfig("anthropic", "m"))
    fake = FakeProvider(["What does `-` do to a negative `b`?"])
    monkeypatch.setattr(factory, "get_provider", lambda cfg: fake)

    r = CliRunner().invoke(app, ["hint", "py-99-demo"], input="y\n")

    assert r.exit_code == 0, r.output
    output = " ".join(r.output.split())  # wherever Rich wraps the consent question
    assert (
        "AI help sends what you ask about to Claude (Anthropic): your question and any files "
        "you attach; for an exercise, its prompt, your code and the failing test output; for a "
        "design review, the design prompt, its checklist and your design file; and, after you "
        "read a course page, its topic and page titles. Allow this from now on?"
    ) in output
    assert "Hint 1 of 3" in r.output and "What does - do to a negative b?" in r.output
    assert len(fake.requests) == 1


def test_cli_ctrl_c_while_a_hint_waits_exits_0_quietly(cli_env, monkeypatch):
    class Interrupted(FakeProvider):
        def stream(self, req):
            raise KeyboardInterrupt
            yield

    fail_a_changed_attempt(cli_env)
    save_config(AppConfig("anthropic", "m"))
    monkeypatch.setattr(factory, "get_provider", lambda cfg: Interrupted([]))

    r = CliRunner().invoke(app, ["hint"], input="y\n")

    assert r.exit_code == 0, r.output
    assert "(cancelled)" in r.output and "Cancelled." not in r.output


def test_main_prints_errors_without_traceback(monkeypatch, capsys):
    def fail():
        raise AEPError("Broken.", hint="Fix it.")

    monkeypatch.setattr(cli, "get_command", lambda app: fail)
    with pytest.raises(SystemExit) as info:
        cli.main()
    assert info.value.code == 1
    err = capsys.readouterr().err
    assert "Broken.\nFix it." in err and "Traceback" not in err


# --- practice course -------------------------------------------------------------------------


def never_ask(monkeypatch):
    def asked(self, question, *args, **kwargs):
        raise AssertionError(f"asked: {question}")

    for name in ("choose", "confirm", "ask_text"):
        monkeypatch.setattr(RichUI, name, asked)


def test_course_without_terminal_prints_and_exits(course_content, monkeypatch):
    never_ask(monkeypatch)
    with Progress(data_dir() / "progress.db") as progress:
        progress.mark_page_read("t01-demo-topic", "01-what-it-is.md")

    r = run("course")  # CliRunner's stdin and stdout are not a terminal

    assert r.exit_code == 0, r.output
    lines = r.output.splitlines()
    assert lines[0] == "AI engineering"
    [row] = [line.split() for line in lines if "Demo topic" in line]
    assert row == ["1", "Demo", "topic", "1", "of", "3", "–", "not", "solved"]
    assert " ".join(r.output.split()).endswith(
        "`practice course N` prints a topic. Run `practice course` in a terminal to read, take "
        "quizzes and test yourself."
    )

    r = run("course", "1")

    assert r.exit_code == 0, r.output
    for title in ("What ranking is", "Scoring a passage", "Where word counts fail"):
        assert title in r.output
    out = r.output
    page_1, page_2, page_3 = (out.index(f"1 · Demo topic · page {n} of 3") for n in (1, 2, 3))
    summary = out.index("A small topic the tests can load.")
    assert page_1 < summary < out.index("To prepare:") < out.index("What ranking is") < page_2
    assert page_3 < out.index("Where word counts fail") < out.index("Read more:")
    assert out.count("A small topic the tests can load.") == out.count("Read more:") == 1
    with Progress(data_dir() / "progress.db") as progress:  # printing isn't reading
        assert progress.pages_read() == {"t01-demo-topic": {"01-what-it-is.md"}}


def test_course_in_a_terminal_opens_the_menu(course_content, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: True)

    r = CliRunner().invoke(app, ["course"], input="4\n5\n")  # Project ideas, then leave

    assert r.exit_code == 0, r.output
    assert "AI engineering" in r.output and "Start: 1 · Demo topic" in r.output
    assert "Rank your own notes" in r.output
    assert r.output.count("Leave the course") == 2  # the menu came back after the projects


def test_course_in_a_terminal_opens_a_topic(course_content, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: True)

    r = CliRunner().invoke(app, ["course", "demo-topic"], input="3\n5\n")  # back, leave

    assert r.exit_code == 0, r.output
    assert "1 · Demo topic · page 1 of 3" in r.output and "Next page" in r.output


def test_course_projects(course_content, monkeypatch):
    never_ask(monkeypatch)
    r = run("course", "--projects")
    assert r.exit_code == 0, r.output
    assert "Rank your own notes" in r.output and "Weigh rare words more" in r.output


def test_course_unknown_topic(course_content):
    r = run("course", "nope")
    assert r.exit_code == 1 and "There is no course topic called 'nope'." in r.output


def test_course_without_topics_says_so(cli_env):
    r = run("course")
    assert r.exit_code == 0 and "No course has topics yet." in r.output


def test_course_test_without_terminal_refuses(course_content, monkeypatch):
    never_ask(monkeypatch)

    r = run("course", "--test")

    assert r.exit_code == 1, r.output
    assert "The test asks questions, so it needs a terminal." in r.output
    with Progress(data_dir() / "progress.db") as progress:
        assert progress.course_tests() == []


def test_course_test_in_a_terminal(course_content, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: True)

    # A wrong answer, back to the course menu from the results, then leave.
    r = CliRunner().invoke(
        app, ["course", "--test", "--quick", "--topics", "1"], input="no idea\n2\n5\n"
    )

    assert r.exit_code == 0, r.output
    assert "Test results" in r.output and "Overall: 0 of 1 correct (0%)" in r.output
    assert "Start: 1 · Demo topic" in r.output
    with Progress(data_dir() / "progress.db") as progress:
        [record] = progress.course_tests()
    assert (record.kind, record.scores) == ("quick", {"t01-demo-topic": (0, 1)})


# --- practice course with more than one course -----------------------------------------------


def edit_yaml(path, change):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


@pytest.fixture
def alpha_and_beta(two_courses, monkeypatch):
    """Both courses shown, and alpha, the first, with a second topic (t02-alpha-more, with
    questions of its own): so topics 1 and 2 are in both courses, as they are in the AI course
    and System design."""
    alpha = two_courses / "courses/alpha"
    more = alpha / "02-alpha-more"
    shutil.copytree(alpha / "01-alpha-basics", more)

    def second_topic(meta):
        meta.update(id="t02-alpha-more", order=2, title="Alpha more")
        meta["project"]["title"] = "Sort your notes"

    edit_yaml(more / "topic.yaml", second_topic)
    (more / "01-words.md").write_text("# More words\n\nWords again.\n", encoding="utf-8")
    edit_yaml(alpha / "course.yaml", lambda meta: meta["groups"][0].update(last=2))

    def more_questions(bank):
        for number in (907, 908, 909):
            question = {"id": f"ai-r{number}", "track": "ai-engineering", "level": "easy"}
            question |= {"type": "short", "topic": "t02-alpha-more", "course": True}
            question |= {"question": f"Is {number} odd?", "answer": "yes", "explanation": "It is."}
            bank["questions"].append(question)

    edit_yaml(two_courses / "recall/ai-engineering.yaml", more_questions)
    monkeypatch.setenv("AEP_SHOW_DRAFTS", "1")
    return two_courses


def test_old_course_forms_still_mean_ai_course(alpha_and_beta, monkeypatch):
    # --test --topics 1,2, in a terminal: the first course's topics 1 and 2, though beta has
    # both numbers too. Both answers wrong, back to the course menu, then leave.
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    r = CliRunner().invoke(
        app,
        ["course", "--test", "--quick", "--topics", "1,2"],
        input="no idea\nno idea\n3\n5\n",
    )
    assert r.exit_code == 0, r.output
    with Progress(data_dir() / "progress.db") as progress:
        [record] = progress.course_tests()
    assert record.course == "alpha"
    assert record.scores == {"t01-alpha-basics": (0, 1), "t02-alpha-more": (0, 1)}

    # Piped `practice course N`: the first course's topic N.
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    never_ask(monkeypatch)
    for number, title in (("1", "Alpha basics"), ("2", "Alpha more")):
        r = run("course", number)
        assert r.exit_code == 0, r.output
        assert f"{number} · {title} · page 1 of 3" in r.output
        assert "Caching" not in r.output and "link shortener" not in r.output

    # Beta really is shown: every course's ideas include its own.
    r = run("course", "--projects")
    assert r.exit_code == 0, r.output
    assert "Beta course" in r.output and "Measure a cache" in r.output

    # --projects N
    r = run("course", "--projects", "2")
    assert r.exit_code == 0, r.output
    assert "Sort your notes" in r.output and "Shorten your own links" not in r.output

    # /course N, and /course --projects N, in the shell
    ctx = build_context(FakeUI(choices=[1, 4]))  # back to the course menu, leave
    with ctx.progress:
        dispatch(ctx, "/course 2")
        dispatch(ctx, "/course --projects 1")
    assert "2 · Alpha more · page 1 of 3" in ctx.ui.text
    assert ctx.ui.asked[1][1] == "Alpha course"  # back to its course's menu
    assert "Count the words in your notes" in ctx.ui.text
    assert "Measure a cache" not in ctx.ui.text and "Caching" not in ctx.ui.text


def test_course_without_terminal_prints_every_course(two_courses, monkeypatch):
    monkeypatch.setenv("AEP_SHOW_DRAFTS", "1")
    never_ask(monkeypatch)

    r = run("course")

    assert r.exit_code == 0, r.output
    lines = [line.strip() for line in r.output.splitlines()]
    assert lines[0] == "Alpha course"
    shown = [
        "Alpha course",
        "Alpha basics",
        "Beta course",
        "Building blocks",
        "Caching",
        "Problems",
        "Design a link shortener",
        "--course",
    ]
    where = [next(i for i, line in enumerate(lines) if text in line) for text in shown]
    assert where == sorted(where)

    # One course, named.
    r = run("course", "--course", "beta")
    assert r.exit_code == 0, r.output
    assert r.output.splitlines()[0] == "Beta course"
    assert "Alpha" not in r.output and "Caching" in r.output

    # A topic of another course, by its prefixed number.
    r = run("course", "s1")
    assert r.exit_code == 0, r.output
    assert "1 · Caching · page 1 of 3" in r.output

    # With the draft hidden, as before.
    monkeypatch.delenv("AEP_SHOW_DRAFTS")
    r = run("course")
    assert r.exit_code == 0, r.output
    assert r.output.splitlines()[0] == "Alpha course"
    assert "Beta" not in r.output and "--course" not in r.output


def test_course_unknown_course_suggests_one(two_courses, monkeypatch):
    monkeypatch.setenv("AEP_SHOW_DRAFTS", "1")
    never_ask(monkeypatch)

    r = run("course", "--projects", "--course", "Beta cours")

    assert r.exit_code == 1
    assert "There is no course called 'Beta cours'." in r.output
    assert "Did you mean beta?" in r.output


SYSTEM_DESIGN_IS_T15 = (
    "This is AI engineering's topic 15. To open the System design course, use --course "
    "system-design."
)


def test_system_design_is_still_ai_topic_15_and_says_so(monkeypatch):
    # The repo's content: the System design course's id is also t15-system-design's slug.
    page = "15 · System design for LLM apps · page 1 of 5"
    # In a terminal, it opens that page, after a line that says so: back, then leave.
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    r = CliRunner().invoke(app, ["course", "system-design"], input="3\n5\n")

    assert r.exit_code == 0, r.output
    out = " ".join(r.output.split())
    assert SYSTEM_DESIGN_IS_T15 in out and page in out
    assert out.index(SYSTEM_DESIGN_IS_T15) < out.index(page)
    with Progress(data_dir() / "progress.db") as progress:
        assert list(progress.pages_read()) == ["t15-system-design"]

    # Piped, it prints the topic, after the same line.
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    never_ask(monkeypatch)
    r = run("course", "system-design")

    assert r.exit_code == 0, r.output
    out = " ".join(r.output.split())
    assert SYSTEM_DESIGN_IS_T15 in out and page in out
    assert out.index(SYSTEM_DESIGN_IS_T15) < out.index(page)
    assert out.count("--course system-design") == 1


def test_a_course_title_as_a_topic_points_to_the_course_option(monkeypatch):
    never_ask(monkeypatch)

    r = run("course", "System design")

    assert r.exit_code == 1
    out = " ".join(r.output.split())
    assert "There is no course topic called 'System design'." in out
    assert "To open the System design course, use --course system-design." in out
    assert "t15" not in out

    # A topic of its own still says nothing of courses.
    r = run("course", "s05")
    assert r.exit_code == 0, r.output
    assert "--course" not in r.output


def test_course_option_clashes_are_refused_before_loading(course_content, monkeypatch):
    never_ask(monkeypatch)
    # A broken config, which only loading the app's context would read.
    config_path().parent.mkdir(parents=True)
    config_path().write_text("provider = [")

    for args, message in (
        (["--quick"], "--quick goes with --test."),
        (["--test", "1"], "--test takes no TOPIC and no --projects."),
        (["--test"], "The test asks questions, so it needs a terminal."),
    ):
        r = run("course", *args)
        assert r.exit_code == 1, r.output
        assert message in r.output and "TOML" not in r.output

    assert not (data_dir() / "progress.db").exists()  # no store was opened

    # A course's name needs the content, so it is checked once that is loaded.
    config_path().unlink()
    r = run("course", "--course", "nope")
    assert r.exit_code == 1
    assert "There is no course called 'nope'." in r.output


def test_course_help_names_the_course_option():
    command = get_command(app).commands["course"]
    helps = {param.name: param.help for param in command.params}
    assert helps["test"] == "Test your skills in a course: 3 questions on each topic."
    assert "--course" in [option for param in command.params for option in param.opts]
    assert command.help.startswith("The courses, a page at a time.")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--quick"], "--quick goes with --test."),
        (["--topics", "1"], "--topics goes with --test."),
        (["1", "--test"], "--test takes no TOPIC and no --projects."),
        (["--projects", "--test"], "--test takes no TOPIC and no --projects."),
        (["--topics", ""], "--topics goes with --test."),
        (["--test", "--topics", ""], "No topic was named."),
        (["--test", "--topics", " , "], "No topic was named."),
    ],
)
def test_course_test_options_that_do_not_go_together(course_content, monkeypatch, args, message):
    never_ask(monkeypatch)

    r = run("course", *args)

    assert r.exit_code == 1
    assert message in r.output
    assert "Use `practice course --test [--quick] [--topics LIST] [--course C]`." in r.output
