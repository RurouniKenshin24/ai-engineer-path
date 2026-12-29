"""The shell's slash commands: parsing, the registry and dispatch.

Handlers call the same services as the CLI and show things only through ctx.ui, so
every command runs in tests with a FakeUI and no terminal. Commands are added with
@_command.

Most commands split their line as a shell would. A raw command (/ask, /learn) takes the rest
of the line as typed, so an apostrophe in "what's a heap?" is just an apostrophe.
"""

import difflib
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rich.console import RenderableType

from aep import render, services
from aep.app import AppContext
from aep.errors import AEPError, Cancelled, NotFoundError
from aep.resources import all_topics, find_resources

type Options = dict[str, str | bool]
type Handler = Callable[[AppContext, list[str], Options], None]


@dataclass(frozen=True)
class Command:
    name: str
    summary: str
    usage: str
    handler: Handler
    raw: bool = False  # the handler gets the rest of the line as typed, as its one argument


class Quit(Exception):
    """Raised by /quit to end the shell."""


COMMANDS: dict[str, Command] = {}

# A command named in an error the way the CLI runs it, as in "`practice next --id X`".
_CLI_COMMAND = re.compile(r"`practice ([a-z]+)([^`]*)`")
# /ask's options: whole words anywhere in the line.
_ASK_OPTION = re.compile(r"(?<!\S)--(web|image|pdf)(?!\S)")
_UNQUOTED_FILE = re.compile(r"(?:\\.|\S)+")  # a backslash keeps the character after it
_UNCLOSED = "Can't read that: No closing quotation."
_CLOSE_IT = "Close the quote and try again."


def parse_args(text: str) -> tuple[list[str], Options]:
    """Words as a shell splits them; "--name value" and "--name=value" become options.

    An option followed by another option, or by nothing, is a flag set to True.
    """
    try:
        words = shlex.split(text)
    except ValueError as error:  # an unclosed quote
        raise AEPError(f"Can't read that: {error}.", hint=_CLOSE_IT) from None
    args: list[str] = []
    options: Options = {}
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if not word.startswith("--"):
            args.append(word)
            continue
        name, equals, value = word[2:].partition("=")
        if equals:
            options[name] = value
        elif index < len(words) and not words[index].startswith("--"):
            options[name] = words[index]
            index += 1
        else:
            options[name] = True
    return args, options


def parse_ask_line(text: str) -> tuple[str, list[Path], bool]:
    """The question, the files to attach and whether to search the web, from /ask's line.

    --web, --image FILE and --pdf FILE count only as whole words, anywhere in the line. A
    file name with spaces goes in quotes, or with a backslash before each space, as macOS
    Terminal writes a file dragged into it. The rest is the question, as typed.
    """
    pieces: list[str] = []
    files: list[Path] = []
    web = False
    position = 0
    while (option := _ASK_OPTION.search(text, position)) is not None:
        pieces.append(text[position : option.start()])
        position = option.end()
        if option[1] == "web":
            web = True
        else:
            file, position = _file_after(text, position, option[0])
            files.append(file)
    pieces.append(text[position:])
    question = " ".join(piece.strip() for piece in pieces if piece.strip())
    return question, files, web


def _file_after(text: str, position: int, option: str) -> tuple[Path, int]:
    """The file named after an option, and where the line goes on after it."""
    start = len(text) - len(text[position:].lstrip())
    if start == len(text) or _ASK_OPTION.match(text, start):
        raise AEPError(f"{option} needs a file.", hint=_usage("ask"))
    quote = text[start]
    if quote in "'\"":
        end = text.find(quote, start + 1)
        if end == -1:
            raise AEPError(_UNCLOSED, hint=_CLOSE_IT)
        return Path(text[start + 1 : end]).expanduser(), end + 1
    # Up to the first space without a backslash before it; each backslash then goes.
    word = _UNQUOTED_FILE.match(text, start)
    assert word is not None  # text[start] is not a space
    return Path(re.sub(r"\\(.)", r"\1", word[0])).expanduser(), word.end()


def dispatch(ctx: AppContext, line: str) -> None:
    """Run one line typed at the prompt. Only Quit gets out.

    Errors are shown and Ctrl+C shows "(cancelled)"; then the shell carries on. Cancelled
    is silent: the UI that raises it has already said "(cancelled)".
    """
    line = line.strip()
    if not line:
        return
    try:
        if not line.startswith("/"):
            if line.lower() in COMMANDS:  # "next" alone is a command missing its slash
                ctx.ui.show(render.did_you_mean(line.lower()))
                return
            ask = COMMANDS.get("ask")
            if ask is None:
                ctx.ui.show(render.type_help())
            else:
                ask.handler(ctx, [line], {})  # the question as typed, apostrophes and all
            return
        name, _, rest = line[1:].partition(" ")
        name = name.lower()
        command = COMMANDS.get(name)
        if command is None:
            if not name:
                ctx.ui.show(render.type_help())
                return
            close = difflib.get_close_matches(name, COMMANDS, n=1)
            ctx.ui.show(render.unknown_command(name, close[0] if close else None))
            return
        if command.raw:
            rest = rest.strip()
            command.handler(ctx, [rest] if rest else [], {})
        else:
            args, options = parse_args(rest)
            command.handler(ctx, args, options)
    except Quit:
        raise
    except Cancelled:  # the UI that raised it has already shown "(cancelled)"
        pass
    except AEPError as error:
        ctx.ui.show(shell_error(error))
    except (KeyboardInterrupt, EOFError):  # Ctrl+C, or Ctrl+D at a question
        ctx.ui.show(render.cancelled())
    # A bug, or something like a locked database: say so and keep the session going.
    except Exception as error:  # noqa: BLE001
        ctx.ui.show(render.unexpected_error(error))


def shell_error(error: AEPError) -> RenderableType:
    """render.error, naming the shell's own commands as it has them.

    "`practice next --id X`" becomes "`/next --id X`". A command the shell lacks, such as
    `practice setup`, keeps its CLI name.
    """
    hint = None if error.hint is None else _in_shell_words(error.hint)
    return render.error(AEPError(_in_shell_words(str(error)), hint=hint))


def _in_shell_words(text: str) -> str:
    def reword(match: re.Match[str]) -> str:
        name, rest = match.groups()
        return f"`/{name}{rest}`" if name in COMMANDS else match[0]

    return _CLI_COMMAND.sub(reword, text)


def _command(
    name: str, summary: str, usage: str, *, raw: bool = False
) -> Callable[[Handler], Handler]:
    """Register the decorated function as the handler of /name."""

    def register(handler: Handler) -> Handler:
        COMMANDS[name] = Command(name, summary, usage, handler, raw)
        return handler

    return register


@_command("session", "A recall warm-up, then an exercise.", "/session [--minutes M]")
def _session(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("session", args, options, allowed=("minutes",))
    minutes = _count(options, "minutes", "session", default=30)
    exercise = services.run_session(ctx, minutes=minutes)
    if exercise is not None:
        ctx.watch_id = exercise.id


@_command("next", "Open the next exercise.", "/next [--track T] [--level L] [--id ID]")
def _next(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("next", args, options, allowed=("track", "level", "id"))
    track = _text(options, "track", "next")
    level = _text(options, "level", "next")
    exercise_id = _text(options, "id", "next")
    exercise = services.open_exercise(ctx, track=track, level=level, exercise_id=exercise_id)
    if exercise is None:
        filtered = track is not None or level is not None
        more = services.course_exercise_left(ctx)
        ctx.ui.show(render.nothing_left(filtered=filtered, more_in_course=more, shell=True))
    else:
        services.show_exercise(ctx, exercise)
        ctx.watch_id = exercise.id


@_command("check", "Run the tests on your solution.", "/check [ID]")
def _check(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("check", args, options, max_args=1)
    exercise_id = _exercise_id(ctx, args)
    with ctx.check_lock:
        with ctx.ui.busy("Running tests…"):
            outcome = services.check(ctx, exercise_id)
        show_check(ctx, outcome)
    ctx.watch_id = outcome.exercise.id


def show_check(ctx: AppContext, outcome: services.CheckOutcome) -> None:
    """The check report as the shell words it, for /check and for a save."""
    minutes_left = services.session_minutes_left(ctx)
    ctx.ui.show(render.check_report(outcome, shell=True, minutes_left=minutes_left))


@_command("hint", "The next hint: nudge, approach, walkthrough.", "/hint [ID]")
def _hint(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("hint", args, options, max_args=1)
    exercise_id = _exercise_id(ctx, args)
    # Held throughout, so a save's check report can't print into a streamed walkthrough.
    with ctx.check_lock:
        services.hint(ctx, exercise_id)
    ctx.watch_id = exercise_id


@_command(
    "ask",
    "Ask the AI tutor a question.",
    "/ask QUESTION [--web] [--image F] [--pdf F]",
    raw=True,
)
def _ask(ctx: AppContext, args: list[str], options: Options) -> None:
    """Also what plain text typed at the prompt runs."""
    question, files, web = parse_ask_line(args[0] if args else "")
    if not question:
        raise AEPError("/ask needs a question.", hint=_usage("ask"))
    # Held throughout, so a save's check report can't print into the streamed answer.
    with ctx.check_lock:
        services.ask(ctx, question, attachments=files, web=web)


@_command("recall", "Recall questions that are due.", "/recall [--track T] [--count N]")
def _recall(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("recall", args, options, allowed=("track", "count"))
    track = _text(options, "track", "recall")
    services.recall_round(ctx, track=track, count=_count(options, "count", "recall", default=10))


@_command("stats", "Your progress and streak.", "/stats")
def _stats(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("stats", args, options)
    services.show_stats(ctx)


# --quick and --topics LIST go with --test, and the hint of a misused one names them
# (services.check_course_options); --projects is each course menu's "Project ideas". They stay
# out of this usage: /help lines every usage up in one column, and a longer one would squeeze
# every summary beside it at 80 columns.
@_command(
    "course",
    "The courses, a page at a time.",
    "/course [TOPIC] [--course C] [--test]",
)
def _course(ctx: AppContext, args: list[str], options: Options) -> None:
    allowed = ("projects", "test", "quick", "topics", "course")
    _expect("course", args, options, allowed=allowed, max_args=None)
    projects = _flag(options, "projects", args)
    test = _flag(options, "test", args)
    quick = _flag(options, "quick", args)
    topics = _text(options, "topics", "course", keep_empty=True)  # refused when empty
    course = _text(options, "course", "course", keep_empty=True)  # refused when empty
    _expect("course", args, {}, max_args=1)
    topic = args[0] if args else None
    services.check_course_options(
        topic=topic, projects=projects, test=test, quick=quick, topics=topics
    )
    services.check_course_name(ctx, course)
    if projects:
        services.show_projects(ctx, topic, course_id=course)
        return
    if test:
        refs = None if topics is None else services.split_topics(topics)
        kind = "quick" if quick else "full"
        result = services.run_course_test(ctx, kind=kind, topic_refs=refs, course_id=course)
        exercise = None if result is None else result.opened
    elif topic is None:
        exercise = services.course_menu(ctx, course)
    else:
        exercise = services.read_topic(ctx, topic, course_id=course)
    if exercise is not None:
        ctx.watch_id = exercise.id


@_command("learn", "Courses, repos and videos on a topic.", "/learn TOPIC", raw=True)
def _learn(ctx: AppContext, args: list[str], options: Options) -> None:
    if not args:
        raise AEPError("/learn needs a topic.", hint=_usage("learn"))
    topic = args[0]
    resources = ctx.content.resources
    ctx.ui.show(
        render.learn_results(topic, find_resources(resources, topic), all_topics(resources))
    )


@_command("solution", "The reference, once you've solved it.", "/solution [ID]")
def _solution(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("solution", args, options, max_args=1)
    code = services.reference_solution(ctx, _exercise_id(ctx, args))
    ctx.ui.show(render.code_block(code))


@_command(
    "prep",
    "Get ready for a job, from your resume.",
    "/prep [--resume PATH] [--job PATH_OR_URL]",
)
def _prep(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("prep", args, options, allowed=("resume", "job"))
    resume = _text(options, "resume", "prep")
    job = _text(options, "job", "prep")
    # Held throughout, so a save's check report can't print into the run.
    with ctx.check_lock:
        services.run_prep(ctx, resume=resume, job=job)


@_command("model", "Show or switch the AI provider and model.", "/model [PROVIDER [MODEL]]")
def _model(ctx: AppContext, args: list[str], options: Options) -> None:
    _expect("model", args, options, max_args=2)
    services.set_model(ctx, *args)


@_command("help", "List the commands.", "/help")
def _help(ctx: AppContext, args: list[str], options: Options) -> None:
    ctx.ui.show(render.command_list([(c.usage, c.summary) for c in COMMANDS.values()]))


@_command("quit", "Leave the shell (or press Ctrl+D).", "/quit")
def _quit(ctx: AppContext, args: list[str], options: Options) -> None:
    raise Quit


def _expect(
    name: str,
    args: list[str],
    options: Options,
    *,
    allowed: tuple[str, ...] = (),
    max_args: int | None = 0,
) -> None:
    """Reject options the command doesn't take and arguments beyond max_args (None: any)."""
    for option in options:
        if option not in allowed:
            raise AEPError(f"/{name} has no option --{option}.", hint=_usage(name))
    if max_args is not None and len(args) > max_args:
        raise AEPError(f"Too many arguments for /{name}.", hint=_usage(name))


def _flag(options: Options, option: str, args: list[str]) -> bool:
    """Whether a flag (an option without a value) was given.

    parse_args reads the word after any option as its value, so a word after a flag goes back
    among the arguments: "/course --projects 3" names topic 3.
    """
    value = options.get(option, False)
    if isinstance(value, str):
        if value:
            args.append(value)
        return True
    return value


def _text(options: Options, option: str, name: str, *, keep_empty: bool = False) -> str | None:
    """The option's value. None when it isn't given, and when it is given empty, as in
    "--id=", unless keep_empty."""
    value = options.get(option)
    if value is True:
        raise AEPError(f"--{option} needs a value.", hint=_usage(name))
    if keep_empty and value == "":
        return ""
    return value or None


def _count(options: Options, option: str, name: str, *, default: int) -> int:
    """A whole number, 1 or more, as the CLI's min=1 options are."""
    value = _text(options, option, name)
    if value is None:
        return default
    if not value.isdecimal() or int(value) < 1:
        raise AEPError(
            f"Invalid value for --{option}: {value!r}.", hint="Use a whole number, 1 or more."
        )
    return int(value)


def _exercise_id(ctx: AppContext, args: list[str]) -> str:
    """The id given, else the open exercise's, with the shell's wording when there is none."""
    if args:
        return args[0]
    current = services.current_exercise_id(ctx)
    if current is None:
        raise NotFoundError("No exercise is open.", hint="Run /next.")
    return current


def _usage(name: str) -> str:
    return f"Usage: {COMMANDS[name].usage}"
