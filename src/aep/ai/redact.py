"""Keep API keys out of everything the app prints or logs.

redact() replaces the keys the app has registered, and anything shaped like a provider
key, with [REDACTED]. The UI redacts what it shows before Rich lays it out (see ui.py);
install_global_redaction() is the backstop for every other way out: stdout and stderr,
uncaught exceptions and logging.

strip_controls() keeps the terminal's own controls out of what is shown: text from a model
or a web page could otherwise carry an escape sequence that sets the clipboard or clears the
screen. for_terminal() does both.
"""

import io
import logging
import re
import sys
import threading
import traceback
from collections.abc import Callable
from types import TracebackType
from typing import TextIO

REDACTED = "[REDACTED]"
# Patterns for the providers' keys, bearer tokens and labelled values, with two limits so that
# ordinary text the learner reads stays as it is:
# - A key never starts in the middle of a word, so "risk-assessment_pipeline_v2" and
#   "/tmp/disk-cleanup-scripts" keep their "sk-".
# - A labelled value must hold a digit, so "token = tokenizer_encode_batch(x)" stays. The
#   label may follow "_", as in OPENAI_API_KEY=..., but not a letter or digit.


def _word_start(start: str, word: str = "A-Za-z0-9_-") -> str:
    """A regex for start, a key's first characters, where they aren't right after one of the
    word characters, unless those end an escape that stands for a separator: \\n, \\r or \\t
    in a repr, %3D (an encoded "=") in a URL, or an ANSI colour code such as ESC[31m.

    The check comes after start, as lookbehinds that cover start too, so the four provider-key
    patterns (sk-ant-, sk-or-v1-, sk-, AIza) begin with the key's own characters and re scans
    for them; the labelled pattern ignores case, so it is still tried at every position, and
    the Bearer pattern has no boundary check. start must have one width, and so must a
    lookbehind, so each width of escape is its own alternate."""
    escapes = (r"\\[nrt]", "%3[Dd]", r"\x1b\[\dm", r"\x1b\[\d\dm")
    alternates = [f"(?<![{word}]{start})", *(f"(?<={e}{start})" for e in escapes)]
    return start + "(?:" + "|".join(alternates) + ")"


# The labels, each of one width: api_key or api-key, apikey, token and secret.
_LABEL_STARTS = "|".join(
    _word_start(label, "A-Za-z0-9") for label in ("api[_-]key", "apikey", "token", "secret")
)
KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(_word_start("sk-ant-") + r"[A-Za-z0-9_-]{16,}"),  # Anthropic
    re.compile(_word_start("sk-or-v1-") + r"[A-Za-z0-9]{16,}"),  # OpenRouter
    re.compile(_word_start("sk-") + r"(proj-)?[A-Za-z0-9_-]{20,}"),  # OpenAI
    re.compile(_word_start("AIza") + r"[0-9A-Za-z_-]{30,}"),  # Google
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/-]{16,}"),
    re.compile(rf"(?i)(?:{_LABEL_STARTS})" + r"[\"'=:\s]+(?=[A-Za-z0-9._-]*\d)[A-Za-z0-9._-]{16,}"),
)
_MIN_SECRET_LENGTH = 8  # anything shorter would match ordinary text
# C0 and C1 control characters but tab and line feed. ESC (and C1's CSI) starts a terminal
# escape sequence: from model text or a web page's title, OSC 52 could set the clipboard,
# OSC 0 the window title, and CSI codes could clear the screen or move the cursor.
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

_lock = threading.Lock()
_secrets: tuple[str, ...] = ()  # registered values, longest first


def register_secret(value: str) -> None:
    """Redact this exact value from now on, whatever its shape (a proxy key, say)."""
    global _secrets
    if len(value) < _MIN_SECRET_LENGTH:
        return
    with _lock:
        if value not in _secrets:
            # Longest first, so a value that contains another is replaced whole.
            _secrets = tuple(sorted({*_secrets, value}, key=len, reverse=True))


def redaction_patterns() -> tuple[re.Pattern[str], ...]:
    """What redact() replaces, in its order: registered values, then KEY_PATTERNS."""
    return (*(re.compile(re.escape(value)) for value in _secrets), *KEY_PATTERNS)


def redact(text: str) -> str:
    """The text with registered values, then anything key-shaped, replaced by [REDACTED]."""
    for pattern in redaction_patterns():
        text = pattern.sub(REDACTED, text)
    return text


def strip_controls(text: str) -> str:
    """The text without control characters, but for tabs and line breaks (\n), so nothing
    in it can reach the terminal as an escape sequence. What follows an escape stays, as
    plain text: "\x1b[2J" becomes "[2J"."""
    return CONTROL_CHARACTERS.sub("", text)


def for_terminal(text: str) -> str:
    """The text as the terminal may show it: redacted and without control characters. The
    redaction sees a key right after a colour code. If a control character was removed, the
    text is redacted again, for a key it had split, whole once it is gone; with none removed
    a second pass would change nothing."""
    redacted = redact(text)
    stripped = strip_controls(redacted)
    return stripped if stripped == redacted else redact(stripped)


class RedactingStream(io.TextIOBase):
    """Redacts each write, then passes it to the stream it wraps.

    It has no .buffer on purpose: click and prompt_toolkit write bytes to a text stream's
    buffer when it has one, which would go past the redaction.
    """

    def __init__(self, inner: TextIO) -> None:
        super().__init__()
        self._inner = inner

    def write(self, text: str) -> int:
        if not isinstance(text, str):  # as any text stream does; click probes with bytes
            raise TypeError(f"write() argument must be str, not {type(text).__name__}")
        self._inner.write(redact(text))
        return len(text)

    def flush(self) -> None:
        # Also called when this wrapper is garbage collected, maybe after the inner
        # stream was closed.
        if not getattr(self._inner, "closed", False):
            self._inner.flush()

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return self._inner.isatty()

    def fileno(self) -> int:
        return self._inner.fileno()

    @property
    def encoding(self) -> str:
        return self._inner.encoding

    @property
    def errors(self) -> str | None:
        return getattr(self._inner, "errors", None)


def install_global_redaction() -> None:
    """Redact what goes to stdout and stderr, uncaught exceptions and every log record.

    Calling it again changes nothing.
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is not None and not isinstance(stream, RedactingStream):
            setattr(sys, name, RedactingStream(stream))
    sys.excepthook = _print_redacted_traceback
    logging.getLogger().addFilter(_FILTER)  # addFilter skips a filter that is there already
    # A logger's filters see only the records logged on that logger, not those passed up
    # from the loggers below it, so every record is also redacted as it is made.
    factory = logging.getLogRecordFactory()
    if not isinstance(factory, _RedactingRecordFactory):
        logging.setLogRecordFactory(_RedactingRecordFactory(factory))


def _print_redacted_traceback(
    exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None
) -> None:
    if sys.stderr is not None:
        sys.stderr.write(redact("".join(traceback.format_exception(exc_type, exc, tb))))
        sys.stderr.flush()


def _redact_record(record: logging.LogRecord) -> None:
    """Redact the message with its arguments filled in, the traceback and the stack."""
    try:
        message = record.getMessage()
    except Exception:  # noqa: BLE001 - arguments that don't fit: logging reports it, redacted
        return  # by stderr's RedactingStream
    record.msg, record.args = redact(message), ()
    if record.exc_info and not record.exc_text:
        record.exc_text = _FORMATTER.formatException(record.exc_info)
    if record.exc_text:
        record.exc_text = redact(record.exc_text)
        # A handler may draw its own traceback from exc_info (RichHandler does), past the
        # redaction; without it, Formatter.format prints the redacted exc_text instead.
        record.exc_info = None
    if record.stack_info:
        record.stack_info = redact(record.stack_info)


class _RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        _redact_record(record)
        return True


class _RedactingRecordFactory:
    def __init__(self, make_record: Callable[..., logging.LogRecord]) -> None:
        self._make_record = make_record

    def __call__(self, *args: object, **kwargs: object) -> logging.LogRecord:
        record = self._make_record(*args, **kwargs)
        _redact_record(record)
        return record


_FILTER = _RedactingFilter()
_FORMATTER = logging.Formatter()
