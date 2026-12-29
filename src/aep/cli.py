"""The `practice` command."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table
from typer.core import TyperGroup
from typer.main import get_command

from aep import __version__, render, services
from aep.ai.redact import install_global_redaction
from aep.app import AppContext, build_context
from aep.content import LEVELS, Level, load_content
from aep.errors import AEPError, NotFoundError
from aep.linkcheck import (
    annotation,
    append_step_summary,
    check_links,
    count_line,
    escape_command_data,
    failure_line,
    in_github_actions,
    is_refusal,
    page_urls,
    summary_markdown,
)
from aep.paths import content_dir, repo_root
from aep.resources import all_topics, find_resources, render_resources_md
from aep.setup_flow import default_test_call, run_setup
from aep.shell.app import run_shell
from aep.shell.ui import ShellUI
from aep.ui import UI, RichUI
from aep.validate import validate_content


class _Group(TyperGroup):
    """Shows an AEPError from any command, sub-apps included, as a red message without a
    traceback, and exits 1."""

    def invoke(self, ctx: typer.Context) -> Any:
        try:
            return super().invoke(ctx)
        except AEPError as error:
            _print_error(error)
            raise typer.Exit(1) from None


# No pretty exceptions: Typer would draw the traceback with Rich at the terminal's width,
# where a key in it can be split across lines, past the redaction. An unexpected error
# goes to the redacting sys.excepthook instead, as a plain traceback.
app = typer.Typer(add_completion=False, cls=_Group, pretty_exceptions_enable=False)
dev_app = typer.Typer(no_args_is_help=True, help="Tools for working on the app and its content.")
app.add_typer(dev_app, name="dev", hidden=True)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"practice {__version__}")
        raise typer.Exit()


def _print_error(error: AEPError) -> None:
    RichUI(Console(stderr=True)).show(render.error(error))


@contextmanager
def _app_context(ui: UI | None = None, *, read_config: bool = True) -> Iterator[AppContext]:
    ctx = build_context(ui or RichUI(), read_config=read_config)
    with ctx.progress:
        yield ctx


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_print_version, is_eager=True, help="Show the version and exit."
        ),
    ] = False,
) -> None:
    """Rebuild your coding recall. No AI first."""
    if ctx.invoked_subcommand is not None:
        return
    if _interactive():
        with _app_context(ShellUI()) as app_ctx:
            run_shell(app_ctx)
    else:  # piped or redirected: there is no one to type at a prompt
        typer.echo(ctx.get_help())


@app.command("next")
def next_exercise(
    track: Annotated[
        str | None,
        typer.Option(
            metavar="TRACK",
            help="Pick from this track: python, practical, algorithms, or a course's own,"
            " such as ai.",
        ),
    ] = None,
    level: Annotated[Level | None, typer.Option(help="Pick at this level.")] = None,
    exercise_id: Annotated[
        str | None, typer.Option("--id", metavar="ID", help="Open this exercise.")
    ] = None,
) -> None:
    """Open the next exercise."""
    with _app_context() as ctx:
        exercise = services.open_exercise(ctx, track=track, level=level, exercise_id=exercise_id)
        if exercise is None:
            filtered = track is not None or level is not None
            more = services.course_exercise_left(ctx)
            ctx.ui.show(render.nothing_left(filtered=filtered, more_in_course=more))
            return
        services.show_exercise(ctx, exercise)


@app.command()
def check(
    exercise_id: Annotated[
        str | None, typer.Argument(metavar="[ID]", help="Default: the open exercise.")
    ] = None,
) -> None:
    """Run the tests on your solution. Exits 0 only when every test passes."""
    with _app_context() as ctx:
        with ctx.ui.busy("Running tests…"):
            outcome = services.check(ctx, exercise_id)
        ctx.ui.show(render.check_report(outcome))
    if not outcome.result.all_passed:
        raise typer.Exit(1)


@app.command()
def hint(
    exercise_id: Annotated[
        str | None, typer.Argument(metavar="[ID]", help="Default: the open exercise.")
    ] = None,
) -> None:
    """The next hint: a nudge, then the approach, then a full walkthrough."""
    with _app_context() as ctx:
        services.hint(ctx, exercise_id)


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="Your question, in quotes.")],
    image: Annotated[
        list[Path] | None,
        typer.Option(
            "--image", metavar="FILE", help="Attach a PNG, JPEG, WebP or GIF. Repeatable."
        ),
    ] = None,
    pdf: Annotated[
        list[Path] | None,
        typer.Option("--pdf", metavar="FILE", help="Attach a PDF. Repeatable."),
    ] = None,
    web: Annotated[bool, typer.Option("--web", help="Let the model search the web.")] = False,
) -> None:
    """Ask the AI tutor a question, with images, PDFs or a web search."""
    with _app_context() as ctx:
        services.ask(ctx, question, attachments=[*(image or ()), *(pdf or ())], web=web)


@app.command()
def prep(
    resume: Annotated[
        str | None,
        typer.Option(
            "--resume", metavar="PATH", help="Your resume: a .txt, .md, .pdf or image file."
        ),
    ] = None,
    job: Annotated[
        str | None,
        typer.Option(
            "--job", metavar="PATH_OR_URL", help="The job post: a file, or an https:// page."
        ),
    ] = None,
) -> None:
    """Get ready for a job: a gap analysis, a study plan and drafts, from your resume."""
    with _app_context() as ctx:
        services.run_prep(ctx, resume=resume, job=job)


@app.command()
def recall(
    track: Annotated[
        str | None,
        typer.Option(
            metavar="TRACK",
            help="Ask from this track: python, algorithms, or a course's own,"
            " such as ai-engineering.",
        ),
    ] = None,
    count: Annotated[int, typer.Option(min=1, help="The most questions to ask.")] = 10,
) -> None:
    """Answer the recall questions that are due, then new ones."""
    with _app_context() as ctx:
        services.recall_round(ctx, track=track, count=count)


@app.command()
def session(
    minutes: Annotated[int, typer.Option(min=1, help="How long you have.")] = 30,
) -> None:
    """A short recall warm-up, then the next exercise."""
    with _app_context() as ctx:
        services.run_session(ctx, minutes=minutes)


@app.command()
def course(
    topic: Annotated[
        str | None,
        typer.Argument(
            metavar="[TOPIC]",
            help=(
                "A topic's number, id or name: 1, t01-llm-fundamentals or llm-fundamentals. "
                "A number is the first course's topic, unless --course names another; after a "
                "course's letter (t1) it is that course's."
            ),
        ),
    ] = None,
    course: Annotated[
        str | None,
        typer.Option(
            "--course",
            metavar="COURSE",
            help=(
                'A course, by its id or title: ai-engineering or "AI engineering". Its menu '
                "opens, and a number, --test and --projects mean its topics."
            ),
        ),
    ] = None,
    projects: Annotated[
        bool, typer.Option("--projects", help="List the project ideas, or TOPIC's.")
    ] = False,
    test: Annotated[
        bool,
        typer.Option("--test", help="Test your skills in a course: 3 questions on each topic."),
    ] = False,
    quick: Annotated[
        bool, typer.Option("--quick", help="With --test: 1 question on each topic.")
    ] = False,
    topics: Annotated[
        str | None,
        typer.Option(
            "--topics",
            metavar="LIST",
            help="With --test: only these topics, numbers, ids or names separated by commas.",
        ),
    ] = None,
) -> None:
    """The courses, a page at a time.

    In a terminal it asks which course first, when there is more than one and --course names none.

    Without a terminal it asks nothing: it prints the topics with your progress, or TOPIC's pages.

    A test asks questions, so it needs a terminal.
    """
    # Before the context: these need no content, config or store.
    services.check_course_options(
        topic=topic, projects=projects, test=test, quick=quick, topics=topics
    )
    if test and not _interactive():  # a test is all questions: there is nothing to print
        raise AEPError("The test asks questions, so it needs a terminal.")
    with _app_context() as ctx:
        services.check_course_name(ctx, course)
        if test:
            refs = None if topics is None else services.split_topics(topics)
            kind = "quick" if quick else "full"
            services.run_course_test(ctx, kind=kind, topic_refs=refs, course_id=course)
        elif projects:
            services.show_projects(ctx, topic, course_id=course)
        elif not _interactive():  # piped or redirected: there is no one to answer
            if topic is None:
                services.show_topics(ctx, course)
            else:
                services.show_topic_pages(ctx, topic, course_id=course)
        elif topic is None:
            services.course_menu(ctx, course)
        else:
            services.read_topic(ctx, topic, course_id=course)


@app.command()
def learn(
    topic: Annotated[str, typer.Argument(help="A topic, resource id or word from a title.")],
) -> None:
    """Free courses, repositories and videos on a topic."""
    with _app_context() as ctx:
        resources = ctx.content.resources
        found = find_resources(resources, topic)
        ctx.ui.show(render.learn_results(topic, found, all_topics(resources)))


@app.command()
def stats() -> None:
    """Exercises solved without AI and with help, by track and level; your streak; your
    course progress."""
    with _app_context() as ctx:
        services.show_stats(ctx)


@app.command()
def solution(
    exercise_id: Annotated[
        str | None, typer.Argument(metavar="[ID]", help="Default: the open exercise.")
    ] = None,
) -> None:
    """Show the reference solution, once solved or after the walkthrough hint."""
    with _app_context() as ctx:
        ctx.ui.show(render.code_block(services.reference_solution(ctx, exercise_id)))


@app.command()
def setup() -> None:
    """Choose your AI provider and model, store the key and test it."""
    # Without reading the config: this is the command that repairs a broken one.
    with _app_context(read_config=False) as ctx:
        run_setup(ctx, test_call=default_test_call)


@dev_app.command()
def validate(
    no_run: Annotated[
        bool, typer.Option("--no-run", help="Skip running reference and starter code.")
    ] = False,
) -> None:
    """Check the content folder for problems."""
    report = validate_content(content_dir(), run=not no_run)
    for problem in report.problems:
        typer.echo(problem)

    table = Table("kind", "track", "level", "count")
    for key in sorted(report.counts, key=lambda k: (k[0], k[1], LEVELS.index(k[2]))):
        table.add_row(*key, str(report.counts[key]))
    Console().print(table)

    total = len(report.problems)
    typer.echo(f"{total} problem{'' if total == 1 else 's'}")
    if total:
        raise typer.Exit(1)


@dev_app.command()
def resources(
    check: Annotated[
        bool, typer.Option("--check", help="Only fail if RESOURCES.md is out of date.")
    ] = False,
) -> None:
    """Write RESOURCES.md from content/resources.yaml."""
    root = content_dir()
    if not (root / "resources.yaml").is_file():
        # An empty bundle would overwrite the committed list with a bare heading.
        raise NotFoundError(f"No resources.yaml in {root}")
    text = render_resources_md(load_content(root).resources)
    target = repo_root() / "RESOURCES.md"
    if not check:
        target.write_text(text, encoding="utf-8", newline="\n")
        typer.echo(f"Wrote {target}")
    elif not target.is_file() or target.read_text(encoding="utf-8") != text:
        typer.echo("RESOURCES.md is out of date: run `practice dev resources`.")
        raise typer.Exit(1)


@dev_app.command()
def linkcheck() -> None:
    """Check that every resource URL, LeetCode link and link in a lesson page still answers.

    A site that refuses automated requests (403, 429) gets a warning, not a failure.
    """
    content = load_content(content_dir())
    urls = [resource.url for resource in content.resources.values()]
    urls += [ex.meta.leetcode_link for ex in content.exercises.values() if ex.meta.leetcode_link]
    for topic in content.topics.values():
        for page in topic.pages:
            urls += page_urls(page.read_text(encoding="utf-8"))
    urls = list(dict.fromkeys(urls))  # each once, in order
    actions = in_github_actions()
    broken, unverified = [], []
    for url, problem in check_links(urls):
        refused = is_refusal(problem)
        (unverified if refused else broken).append((url, problem))
        if actions:
            typer.echo(annotation(url, problem))
        else:
            typer.echo(("warning: " if refused else "") + failure_line(url, problem))
    typer.echo(count_line(len(urls), len(broken), len(unverified)))
    if actions:
        problem = append_step_summary(summary_markdown(len(urls), broken, unverified))
        if problem:
            message = escape_command_data(f"could not write the step summary: {problem}")
            typer.echo(f"::warning::{message}")
    if broken:
        raise typer.Exit(1)


def main() -> None:
    install_global_redaction()  # first, before anything can print
    try:
        # Not app(): Typer's __call__ replaces sys.excepthook with its own, which hands
        # an unexpected error to the hook there was before, not the redacting one.
        get_command(app)()
    except AEPError as error:  # raised outside any command, e.g. while parsing options
        _print_error(error)
        sys.exit(1)
