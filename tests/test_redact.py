"""Keys never reach the screen, the logs or the shell history.

The keys here are made up and built by concatenation, so no key-shaped string sits in the
source for a secret scanner to flag. conftest's restore_global_output undoes
install_global_redaction() after each test, and forget_registered_secrets forgets the
secrets a test registered.
"""

import io
import logging
import os
import random
import re
import subprocess
import sys

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.columns import Columns
from rich.console import Console, Group
from rich.logging import RichHandler
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from aep import cli, render, services
from aep import ui as ui_module
from aep.ai.redact import (
    KEY_PATTERNS,
    REDACTED,
    RedactingStream,
    for_terminal,
    install_global_redaction,
    redact,
    register_secret,
    strip_controls,
)
from aep.checker import CheckedTest, CheckResult
from aep.content import DesignPrompt, load_content
from aep.errors import AEPError
from aep.paths import data_dir
from aep.progress import CheckRecord
from aep.services import CheckOutcome
from aep.shell import app as shell_app
from aep.shell.commands import COMMANDS, Command, dispatch
from aep.shell.watcher import _log_error
from aep.ui import RichUI

SECRET = "sk-ant-api03-" + "a" * 40
SECRETS = [SECRET, "sk-or-v1-" + "b" * 64, "sk-proj-" + "c" * 48, "AIza" + "d" * 35]
NOTHING_NEW = CheckRecord(newly_unlocked=False, newly_solved=False, solved_without_ai=None)
SEPARATORS = [" ", "=", "'", '"', "/"]
ESCAPES = ["\\n", "\\r", "\\t", "%3D", "%3d", "\x1b[1m", "\x1b[31m"]
LABELLED = [
    ("Authorization: Bearer " + "e" * 24, "e" * 24),
    ("api_key=" + "f1" * 10, "f1" * 10),
    ('api_key = "' + "abc123" * 3 + '"', "abc123" * 3),
    ('export MY_TOKEN="' + "g" * 19 + '7"', "g" * 19 + "7"),
    ("OPENAI_API_KEY=" + "abc123" * 3, "abc123" * 3),
    ("client secret: " + "h" * 18 + "42", "h" * 18 + "42"),
]
ORDINARY = [
    "def f(x): return x  # O(n)",
    "Count each token: tokens = text.split()  # see the api_key docs",
    # No key starts in the middle of a word.
    "risk-assessment_pipeline_v2",
    "/tmp/disk-cleanup-scripts-folder",
    "mask-AIza" + "b" * 35,
    # A labelled value must hold a digit, so names and calls stay.
    "token = tokenizer_encode_batch(x)",
    "secret: the_hidden_requirement_list",
    "max_token_count_for_model_secret_handling",
    # A label never starts in the middle of a word either, even before a value with a digit.
    "subtoken = encode_batch_v2_helper",
    "mysecret: " + "rotate_every_90_days_now",  # split, so no secret scanner flags it
]


def squeezed(text: str) -> str:
    """The text without line breaks, spaces or box-drawing, so a wrapped key is whole again."""
    return re.sub(r"[\s\u2500-\u257f]", "", text)


def narrow_ui() -> tuple[RichUI, io.StringIO]:
    """A RichUI 40 columns wide, writing straight to a StringIO with no RedactingStream."""
    out = io.StringIO()
    return RichUI(Console(file=out, width=40, color_system=None)), out


def assert_redacted(output: str) -> None:
    assert SECRET not in squeezed(output)
    assert REDACTED in squeezed(output)


# --- redact() ---------------------------------------------------------------------------


@pytest.mark.parametrize("secret", SECRETS)
def test_key_shaped_strings_are_redacted(secret):
    out = redact(f"401: key {secret} rejected")
    assert secret not in out and REDACTED in out


@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize("before", SEPARATORS)
def test_a_key_right_after_a_separator_is_redacted(secret, before):
    assert redact(f"KEY{before}{secret}") == f"KEY{before}{REDACTED}"


@pytest.mark.parametrize(("text", "value"), LABELLED)
def test_bearer_tokens_and_labelled_values_are_redacted(text, value):
    out = redact(f"request failed: {text}")
    assert value not in out and REDACTED in out


def test_registered_secret_without_known_shape():
    register_secret("proxy-key-12345")
    assert redact("POST with proxy-key-12345 failed") == f"POST with {REDACTED} failed"


def test_values_shorter_than_8_characters_are_not_registered():
    register_secret("abc1234")
    assert redact("abc1234") == "abc1234"


def test_the_longer_of_two_registered_values_goes_whole():
    register_secret("proxy-key-1")
    register_secret("proxy-key-12345")
    assert redact("proxy-key-12345") == REDACTED


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_code_is_untouched(text):
    assert redact(text) == text


@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize("before", ESCAPES)
def test_a_key_right_after_an_escape_is_redacted(secret, before):
    # \n in a repr, an encoded "=" in a URL and a colour code all end in a letter or digit.
    assert redact(f"'x{before}{secret}'") == f"'x{before}{REDACTED}'"


@pytest.mark.parametrize("before", ["\\n", "%3D", "\x1b[31m"])
def test_a_labelled_value_right_after_an_escape_is_redacted(before):
    value = "abc123" * 3
    assert value not in redact(f"{before}api_key={value}")


def test_a_coloured_key_loses_its_colour_and_is_still_redacted():
    assert for_terminal(f"\x1b[31m{SECRET}\x1b[0m") == f"[31m{REDACTED}[0m"


def test_a_key_a_control_character_split_is_redacted_once_it_is_whole():
    split = SECRET[:20] + "\x00" + SECRET[20:]
    assert redact(split) != REDACTED  # the pattern can't see it across the NUL
    assert for_terminal(f"key {split} rejected") == f"key {REDACTED} rejected"


# --- The patterns and for_terminal(), against a simpler form of the patterns --------------

# REFERENCE_PATTERNS are KEY_PATTERNS with the word boundary checked before each key's first
# characters. KEY_PATTERNS check it after them, so re can scan for the key first; what
# matches must be the same.
_ESCAPES_BEFORE = (r"\\[nrt]", "%3[Dd]", r"\x1b\[\dm", r"\x1b\[\d\dm")


def _boundary_before(word: str) -> str:
    escapes = (f"(?<={e})" for e in _ESCAPES_BEFORE)
    return "(?:" + "|".join([f"(?<![{word}])", *escapes]) + ")"


REFERENCE_PATTERNS = (
    re.compile(_boundary_before("A-Za-z0-9_-") + r"sk-ant-[A-Za-z0-9_-]{16,}"),
    re.compile(_boundary_before("A-Za-z0-9_-") + r"sk-or-v1-[A-Za-z0-9]{16,}"),
    re.compile(_boundary_before("A-Za-z0-9_-") + r"sk-(proj-)?[A-Za-z0-9_-]{20,}"),
    re.compile(_boundary_before("A-Za-z0-9_-") + r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/-]{16,}"),
    re.compile(
        r"(?i)" + _boundary_before("A-Za-z0-9") + r"(api[_-]?key|token|secret)[\"'=:\s]+"
        r"(?=[A-Za-z0-9._-]*\d)[A-Za-z0-9._-]{16,}"
    ),
)

# What the random strings are built from. \u017f (long s) and \u212a (the Kelvin sign) match
# "s" and "k" when case is ignored.
_PIECES = (
    *("sk-", "sk-ant-", "sk-or-v1-", "sk-proj-", "proj-", "AIza", "risk-", "bearer ", "Bearer "),
    *("api_key=", "API-KEY:", "apikey ", "token=", "Secret: ", "api", "_key", "TOKEN", "my"),
    *("\u017fecret=", "to\u212aen: ", "api_\u212aey=", "\\n", "\\r", "\\t", "\\x3d", "%3D", "%3d"),
    *("\x1b[31m", "\x1b[1m", "\x1b[38;5;1m", "\x1b[", "\x00", "\n", "_", "-", ".", " ", "="),
    *(":", '"', "'", "/", "a", "Z", "n", "7", "[REDACTED]"),
)
_KEY_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"


def redaction_corpus() -> list[str]:
    """Every string the redaction tests above use, then 4,000 random ones, the same each run."""
    keys = [*SECRETS, *(SECRET[:20] + "\x00" + SECRET[20:] for SECRET in SECRETS)]
    known = [text for text, _ in LABELLED] + ORDINARY + keys
    known += [f"KEY{before}{key}" for before in SEPARATORS for key in keys]
    known += [f"'x{before}{key}'" for before in ESCAPES for key in keys]
    known += [f"{before}api_key={'abc123' * 3}" for before in ESCAPES]
    known += [f"\x1b[31m{key}\x1b[0m" for key in keys]
    rng = random.Random(834)
    for _ in range(4_000):
        parts = []
        for _ in range(rng.randint(1, 12)):
            if rng.random() < 0.25:
                parts.append("".join(rng.choices(_KEY_CHARACTERS, k=rng.randint(16, 40))))
            else:
                parts.append(rng.choice(_PIECES))
        known.append("".join(parts))
    return known


def redact_by_reference(text: str) -> str:
    for pattern in REFERENCE_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def test_each_pattern_replaces_what_its_reference_does():
    corpus = redaction_corpus()
    for reference, pattern in zip(REFERENCE_PATTERNS, KEY_PATTERNS, strict=True):
        matched = 0
        for text in corpus:
            expected = reference.sub(REDACTED, text)
            assert pattern.sub(REDACTED, text) == expected, (reference.pattern, text)
            matched += expected != text
        assert matched >= 40, reference.pattern  # the corpus exercises every pattern


def test_redact_and_for_terminal_agree_with_the_reference():
    for text in redaction_corpus():
        assert redact(text) == redact_by_reference(text), repr(text)
        twice = redact_by_reference(strip_controls(redact_by_reference(text)))
        assert for_terminal(text) == twice, repr(text)


def test_redacting_twice_changes_nothing():
    # for_terminal relies on it: it redacts again only when it removed a control character.
    for text in redaction_corpus():
        once = redact(text)
        assert redact(once) == once, repr(text)


# --- RedactingStream ----------------------------------------------------------------------


class Terminal(io.StringIO):
    """A StringIO that says it is a terminal on file descriptor 7."""

    flushed = 0

    def isatty(self):
        return True

    def fileno(self):
        return 7

    def flush(self):
        self.flushed += 1

    @property
    def encoding(self):
        return "utf-8"


def test_redacting_stream_redacts_what_is_written():
    inner = io.StringIO()
    stream = RedactingStream(inner)
    assert stream.write(f"key {SECRET}\n") == len(f"key {SECRET}\n")
    assert inner.getvalue() == f"key {REDACTED}\n"


def test_redacting_stream_passes_the_rest_through():
    inner = Terminal()
    stream = RedactingStream(inner)
    stream.flush()
    assert stream.isatty() and stream.fileno() == 7 and stream.encoding == "utf-8"
    assert inner.flushed == 1 and stream.writable()
    # No .buffer: click and prompt_toolkit would write bytes to it, past the redaction.
    assert not hasattr(stream, "buffer")


def test_redacting_stream_takes_only_text():
    with pytest.raises(TypeError):
        RedactingStream(io.StringIO()).write(b"bytes")


def test_rich_ui_output_is_redacted():
    out = io.StringIO()
    ui = RichUI(Console(file=RedactingStream(out)))
    for secret in SECRETS:
        ui.show(f"x {secret}")
    assert not [secret for secret in SECRETS if secret in out.getvalue()]


# --- install_global_redaction() -----------------------------------------------------------


def test_install_wraps_stdout_and_stderr_once():
    sys.stdout = out = io.StringIO()
    filters = len(logging.getLogger().filters)
    install_global_redaction()
    install_global_redaction()
    assert isinstance(sys.stdout, RedactingStream) and isinstance(sys.stderr, RedactingStream)
    assert sys.stdout._inner is out  # not a RedactingStream around a RedactingStream
    assert len(logging.getLogger().filters) == filters + 1


def test_printing_after_install_is_redacted():
    out = io.StringIO()
    sys.stdout = out
    install_global_redaction()
    print(f"key {SECRET}")
    assert out.getvalue() == f"key {REDACTED}\n"


def test_excepthook_redacts_tracebacks():
    install_global_redaction()
    sys.stderr = err = io.StringIO()  # no RedactingStream: the hook redacts by itself
    try:
        raise RuntimeError(f"401 for key {SECRET}")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    printed = err.getvalue()
    assert "Traceback (most recent call last)" in printed
    assert SECRET not in printed and f"RuntimeError: 401 for key {REDACTED}" in printed


def test_logging_is_redacted(caplog):
    install_global_redaction()
    try:
        raise RuntimeError(f"bad key {SECRET}")
    except RuntimeError:
        logging.getLogger("aep.anywhere").exception("Call with %s failed", SECRET)
    logging.getLogger().error(f"root logger: {SECRET}")
    logging.getLogger("aep.anywhere").warning("as a dict: %(key)s", {"key": SECRET})

    assert SECRET not in caplog.text and caplog.text.count(REDACTED) == 4
    assert not [r for r in caplog.records if SECRET in r.getMessage()]


def test_a_handler_that_draws_its_own_traceback_gets_the_redacted_one():
    # RichHandler builds its traceback from record.exc_info, not the redacted exc_text.
    install_global_redaction()
    out = io.StringIO()
    handler = RichHandler(console=Console(file=out, width=200), rich_tracebacks=True)
    logger = logging.getLogger("aep.rich_handler_test")
    logger.addHandler(handler)
    try:
        raise RuntimeError(f"bad key {SECRET}")
    except RuntimeError:
        logger.exception("Call failed")
    finally:
        logger.removeHandler(handler)

    assert SECRET not in squeezed(out.getvalue())
    assert f"RuntimeError: bad key {REDACTED}" in out.getvalue()


def test_main_installs_redaction_before_the_command_runs(cli_env, monkeypatch):
    events = []

    def stats(ctx):
        events.append("command")
        raise AEPError("Stopped.")

    monkeypatch.setattr(cli, "install_global_redaction", lambda: events.append("install"))
    monkeypatch.setattr(services, "get_stats", stats)
    monkeypatch.setattr(sys, "argv", ["practice", "stats"])
    with pytest.raises(SystemExit):
        cli.main()
    assert events == ["install", "command"]


def test_main_keeps_the_redacting_excepthook(cli_env, monkeypatch):
    # Typer's own __call__ swaps sys.excepthook for one that skips the redacting hook.
    def boom(ctx):
        raise RuntimeError(f"bad key {SECRET}")

    monkeypatch.setattr(services, "get_stats", boom)
    monkeypatch.setattr(sys, "argv", ["practice", "stats"])
    with pytest.raises(RuntimeError) as raised:
        cli.main()

    sys.stderr = err = io.StringIO()  # no RedactingStream: only the hook can redact
    sys.excepthook(RuntimeError, raised.value, raised.value.__traceback__)
    assert SECRET not in err.getvalue() and REDACTED in err.getvalue()


# --- What the app shows, on a terminal too narrow for a key -------------------------------


def failing_check(exercise, message="", stdout="") -> CheckOutcome:
    result = CheckResult("failed", (CheckedTest("test_add", False, message, stdout),), "", 0.4)
    return CheckOutcome(exercise, result, NOTHING_NEW)


def check_that_did_not_load(exercise, output) -> CheckOutcome:
    return CheckOutcome(exercise, CheckResult("error", (), output, 0.4), NOTHING_NEW)


@pytest.mark.parametrize(
    "make",
    [
        pytest.param(lambda ex: render.error(AEPError(f"bad key {SECRET}")), id="error"),
        pytest.param(
            lambda ex: render.error(AEPError("Bad key.", hint=f"Not {SECRET}")), id="error-hint"
        ),
        pytest.param(lambda ex: render.unexpected_error(RuntimeError(SECRET)), id="unexpected"),
        pytest.param(
            lambda ex: render.check_report(failing_check(ex, message=f"assert '{SECRET}' == 1")),
            id="failure-message",
        ),
        pytest.param(
            lambda ex: render.check_report(failing_check(ex, stdout=f"key: {SECRET}")),
            id="printed-output",
        ),
        pytest.param(
            lambda ex: render.check_report(check_that_did_not_load(ex, f"Error {SECRET}")),
            id="code-did-not-load",
        ),
    ],
)
def test_app_output_is_redacted_before_it_is_wrapped(fixture_exercise, make):
    ui, out = narrow_ui()
    ui.show(make(fixture_exercise))
    assert_redacted(out.getvalue())


@pytest.mark.parametrize(
    "make",
    [
        pytest.param(lambda ex: render.error(AEPError(f"bad key {SECRET}")), id="error"),
        pytest.param(lambda ex: render.unexpected_error(RuntimeError(SECRET)), id="unexpected"),
        pytest.param(
            lambda ex: render.check_report(
                failing_check(ex, message=f"assert '{SECRET}' == 1", stdout=f"key: {SECRET}")
            ),
            id="check-report",
        ),
    ],
)
def test_render_redacts_errors_and_test_output_for_any_console(fixture_exercise, make):
    out = io.StringIO()
    Console(file=out, width=40, color_system=None).print(make(fixture_exercise), crop=False)
    assert_redacted(out.getvalue())


@pytest.mark.parametrize(
    "renderable",
    [
        pytest.param(lambda: f"plain {SECRET}", id="str"),
        pytest.param(lambda: Text(f"text {SECRET}"), id="Text"),
        pytest.param(lambda: Group(Text("first"), Text(f"second {SECRET}")), id="Group"),
        pytest.param(lambda: Panel(Text(f"in a panel {SECRET}"), title=SECRET), id="Panel"),
        pytest.param(lambda: Columns([Text("a"), Text(f"b {SECRET}")]), id="Columns"),
        pytest.param(lambda: table_with(SECRET), id="Table"),
        pytest.param(lambda: render.code_block(f'KEY = "{SECRET}"\n'), id="Syntax"),
        pytest.param(lambda: Syntax(f'KEY = "{SECRET}"', "python", word_wrap=True), id="wrap"),
        pytest.param(lambda: Markdown(f"Your key is `{SECRET}`, so *keep* it."), id="Markdown"),
    ],
)
def test_every_kind_of_renderable_is_redacted_before_layout(renderable):
    ui, out = narrow_ui()
    ui.show(renderable())
    assert_redacted(out.getvalue())


# Markdown's emphasis splits the key in the page's source, so only the rendered text holds it.
SPLIT_KEY = SECRET[:20] + "**" + SECRET[20:] + "**"


@pytest.mark.parametrize(
    "before", ["", "- ", "1. ", "> "], ids=["paragraph", "bullet", "numbered", "quote"]
)
def test_a_course_page_is_redacted_after_markdown_reads_it(course_content, before):
    assert redact(SPLIT_KEY) == SPLIT_KEY  # the source alone gives nothing away
    topic = load_content(course_content).topics["t01-demo-topic"]
    ui, out = narrow_ui()
    ui.show(render.lesson_page(topic, 0, f"# A page\n\n{before}Your key is {SPLIT_KEY} now.\n"))
    assert_redacted(out.getvalue())


def test_a_design_checklist_is_redacted():
    checklist = [f"Keep {SECRET} out of the design", "The API", "The data model"]
    ui, out = narrow_ui()
    ui.show(render.design_prompt(DesignPrompt(id="dp-01-keys", prompt="A", checklist=checklist)))
    assert_redacted(out.getvalue())


def table_with(value: str) -> Table:
    table = Table("name", value)
    table.add_row("key", value)
    return table


def test_redaction_keeps_the_styles_around_a_key():
    out = io.StringIO()
    ui = RichUI(Console(file=out, width=200, color_system="standard", force_terminal=True))
    ui.show(Text.assemble(("Key: ", "bold"), SECRET, (" stays secret", "green")))
    assert SECRET not in out.getvalue()
    assert "\x1b[1mKey: " in out.getvalue() and "\x1b[32m stays secret" in out.getvalue()
    assert REDACTED in out.getvalue()


def test_questions_are_redacted_too(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    ui = RichUI(Console(width=40, color_system=None))  # sys.stdout, where input() writes
    assert ui.confirm(f"Use {SECRET}?") is True
    assert_redacted(capsys.readouterr().out)


def test_streamed_markdown_is_redacted_even_when_a_key_spans_chunks(monkeypatch):
    shown: list[str] = []
    real_markdown = ui_module.Markdown

    def recording_markdown(text, *args, **kwargs):
        shown.append(text)
        return real_markdown(text, *args, **kwargs)

    monkeypatch.setattr(ui_module, "Markdown", recording_markdown)
    ui, out = narrow_ui()

    text = ui.stream_markdown(["key sk-ant-api03-", "a" * 40, " end"])

    assert text == f"key {REDACTED} end"
    assert shown[-1] == text and not [markup for markup in shown if SECRET in markup]
    assert_redacted(out.getvalue())


# --- The shell ----------------------------------------------------------------------------


def test_the_shell_shows_errors_redacted(ctx, monkeypatch):
    def leaky(ctx, args, opts):
        raise AEPError(f"The provider said: bad key {SECRET}", hint=f"Not {SECRET}")

    def broken(ctx, args, opts):
        raise RuntimeError(f"bad key {SECRET}")

    monkeypatch.setitem(COMMANDS, "leaky", Command("leaky", "Leaks.", "/leaky", leaky))
    monkeypatch.setitem(COMMANDS, "broken", Command("broken", "Fails.", "/broken", broken))
    ctx.ui, out = narrow_ui()

    dispatch(ctx, f"/next --id {SECRET}")
    dispatch(ctx, "/leaky")
    dispatch(ctx, "/broken")

    assert_redacted(out.getvalue())
    assert squeezed(out.getvalue()).count(REDACTED) == 4


def test_a_failed_save_check_is_shown_redacted(ctx, monkeypatch):
    def fail(*args):
        raise OSError(f"bad key {SECRET}")

    monkeypatch.setattr(services, "check", fail)
    ctx.ui, out = narrow_ui()

    shell_app.check_saved(ctx, "py-99-demo")

    assert_redacted(out.getvalue())


def test_the_watchers_own_error_log_is_redacted(caplog):
    try:
        raise RuntimeError(f"bad key {SECRET}")
    except RuntimeError as error:
        _log_error(error)
    assert "Watching for saves failed" in caplog.text and "RuntimeError" in caplog.text
    assert SECRET not in caplog.text and REDACTED in caplog.text


def test_the_shell_history_is_stored_redacted(ctx):
    with create_pipe_input() as inp:
        inp.send_text(f"/next --id {SECRET}\n/quit\n")
        shell_app.run_shell(ctx, input=inp, output=DummyOutput())

    history = (data_dir() / "history").read_text()
    assert f"/next --id {REDACTED}" in history and SECRET not in history


# --- The real entry point, in its own process ---------------------------------------------


def run_practice(code: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "COLUMNS": "30"}
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )


def test_an_error_naming_a_key_is_redacted_end_to_end(cli_env):
    r = run_practice("from aep.cli import main; main()", "next", "--id", SECRET)

    assert r.returncode == 1, r.stderr
    assert SECRET not in squeezed(r.stdout + r.stderr) and REDACTED in r.stderr
    assert "Traceback" not in r.stdout + r.stderr


def test_an_unexpected_error_prints_a_redacted_traceback_without_locals(cli_env):
    code = """\
from aep import cli, services

def boom(ctx):
    key = "sk-ant-api03-" + "a" * 40
    raise RuntimeError("bad key " + key)

services.get_stats = boom
cli.main()
"""
    r = run_practice(code, "stats")

    assert r.returncode == 1
    assert "Traceback (most recent call last)" in r.stderr
    assert f"RuntimeError: bad key {REDACTED}" in r.stderr
    assert SECRET not in squeezed(r.stdout + r.stderr)
    assert "locals" not in r.stderr and "╭" not in r.stderr  # no pretty traceback


def test_the_ai_package_imports_no_provider_sdk():
    code = (
        "import sys, aep.ai, aep.ai.redact, aep.ai.keys, aep.ai.capabilities, aep.setup_flow\n"
        "print([m for m in ('anthropic', 'openai', 'google.genai') if m in sys.modules])"
    )
    r = run_practice(code)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"
