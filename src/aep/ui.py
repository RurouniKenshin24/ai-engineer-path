"""How services talk to the learner: show output and ask questions.

Services only see the UI protocol, so the one-shot commands (RichUI), the shell
(ShellUI, a RichUI) and tests (FakeUI) can each answer in their own way.

RichUI redacts secrets from everything it shows, before Rich lays it out.
"""

import getpass
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, suppress
from typing import Protocol

from rich.console import Console, ConsoleOptions, RenderableType
from rich.live import Live
from rich.markdown import Markdown
from rich.padding import Padding
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.protocol import rich_cast
from rich.segment import Segment
from rich.table import Table
from rich.text import Text

from aep.ai.redact import CONTROL_CHARACTERS, REDACTED, for_terminal, redact, redaction_patterns
from aep.errors import Cancelled


class UI(Protocol):
    def show(self, renderable: RenderableType) -> None: ...

    def confirm(self, question: str, *, default: bool = False) -> bool: ...

    def choose(self, question: str, options: Sequence[str], *, default: int | None = None) -> int:
        """The index of the chosen option. Given a default index, Enter takes it."""
        ...

    def ask_text(self, prompt: str) -> str: ...

    def ask_multiline(self, prompt: str) -> str:
        """Several lines, as pasted text. They are kept in no history file."""
        ...

    def ask_secret(self, prompt: str) -> str:
        """Hidden input, never echoed."""
        ...

    def stream_markdown(self, chunks: Iterable[str]) -> str:
        """Show chunks as live Markdown and return the full text.

        Ctrl+C closes the iterator, shows "(cancelled)" and raises errors.Cancelled.
        """
        ...

    def busy(self, text: str) -> AbstractContextManager[None]: ...


class RichUI:
    def __init__(self, console: Console | None = None) -> None:
        # A Console without a fixed file looks up sys.stdout each time it writes
        # (rich 15: Console.file), so output redirected after start-up, as by
        # CliRunner or patch_stdout, still reaches the right place.
        self.console = console or Console()
        _redact_before_layout(self.console)

    def show(self, renderable: RenderableType) -> None:
        # No cropping: lines render.py marks as unwrapped (paths) run on and the
        # terminal wraps them. Everything else already fits the width.
        self.console.print(renderable, crop=False)

    def confirm(self, question: str, *, default: bool = False) -> bool:
        return Confirm.ask(Text(question), default=default, console=self.console)

    def choose(self, question: str, options: Sequence[str], *, default: int | None = None) -> int:
        self.console.print(Text(question))
        self.console.print(_numbered(options))
        numbers = [str(number) for number in range(1, len(options) + 1)]
        # A default shows in the prompt, as "Your choice (2):", and Enter takes it.
        preselected = {} if default is None else {"default": default + 1}
        answer = IntPrompt.ask(
            Text("Your choice"),
            choices=numbers,
            show_choices=False,
            console=self.console,
            **preselected,
        )
        return answer - 1

    def ask_text(self, prompt: str) -> str:
        return Prompt.ask(Text(prompt), console=self.console)

    def ask_multiline(self, prompt: str) -> str:
        self.console.print(Text(f"{prompt} (finish with a line holding only .)"))
        if sys.stdin.isatty():
            # A terminal's own line editing stops a pasted line at 1024 bytes on macOS
            # and hangs; with readline loaded, input() takes it whole. Nothing is saved.
            with suppress(ImportError):
                import readline  # noqa: F401
        lines: list[str] = []
        with suppress(EOFError):
            while (line := input()).rstrip() != ".":
                lines.append(line)
        return "\n".join(lines)

    def ask_secret(self, prompt: str) -> str:
        return getpass.getpass(f"{prompt}: ")

    def stream_markdown(self, chunks: Iterable[str]) -> str:
        iterator = iter(chunks)
        parts: list[str] = []
        try:
            with self.console.status("Thinking…"):
                first = next(iterator, None)
            if first is None:
                return ""
            parts.append(first)
            # The whole text is redacted each time, so a key split across chunks is caught. It
            # loses its control characters before Markdown reads it, as a link's address
            # ends up in a style, past the hook before layout.
            with Live(
                Markdown(for_terminal(first)), console=self.console, vertical_overflow="visible"
            ) as live:
                for chunk in iterator:
                    parts.append(chunk)
                    live.update(Markdown(for_terminal("".join(parts))))
        except KeyboardInterrupt:
            close = getattr(iterator, "close", None)
            if close is not None:
                close()
            self.console.print(Text("(cancelled)", style="dim"))
            raise Cancelled("Cancelled.") from None
        return for_terminal("".join(parts))

    @contextmanager
    def busy(self, text: str) -> Iterator[None]:
        with self.console.status(text):
            yield


def _numbered(options: Sequence[str]) -> RenderableType:
    """The options as "  1. option", one a line, a long one wrapping under its first word
    rather than under the number. The wrapping happens as the console renders, so the
    redaction there still sees each option whole."""
    listing = Table.grid(padding=(0, 1))
    listing.add_column(justify="right", no_wrap=True)
    listing.add_column()
    for number, option in enumerate(options, start=1):
        listing.add_row(Text(f"{number}."), Text(option))
    return Padding(listing, (0, 0, 0, 2), expand=False)


def _redact_before_layout(console: Console) -> None:
    """Have the console redact every string and Text it renders, before laying it out, and
    remove control characters from it (redact.for_terminal).

    Rich renders everything nested (a Panel's body, Table cells, Columns, Markdown
    paragraphs, Syntax) through Console.render, and a Text is wrapped to the width only
    inside it. Redacting there catches a key before a narrow terminal splits it across
    lines, where no pattern would match it any more. Removing control characters there keeps
    an escape sequence in model text or a page title from reaching the terminal; Rich lets
    ESC through.

    It sees only what reaches Console.render as a str or Text. A Markdown link's address
    is kept in a style (an OSC 8 hyperlink) and a Panel's title is shortened before it
    renders, so neither is cleaned here: callers clean such text before building the
    renderable (render.markdown does), and the output stream's redaction is the backstop
    for keys.
    """
    render = console.render

    def redacting_render(
        renderable: RenderableType, options: ConsoleOptions | None = None
    ) -> Iterable[Segment]:
        renderable = rich_cast(renderable)
        if isinstance(renderable, str):
            renderable = for_terminal(renderable)
        elif isinstance(renderable, Text):
            renderable = _redact_text(_strip_controls(_redact_text(renderable)))
        return render(renderable, options)

    console.render = redacting_render


def _redact_text(text: Text) -> Text:
    """The text with secrets replaced, in redact()'s order; the rest keeps its styles."""
    if redact(text.plain) == text.plain:
        return text
    for pattern in redaction_patterns():
        matches = list(pattern.finditer(text.plain))
        if matches:
            text = _replace(text, matches)
    return text


def _strip_controls(text: Text) -> Text:
    """The text without control characters, as redact.strip_controls; the rest keeps its
    styles."""
    matches = list(CONTROL_CHARACTERS.finditer(text.plain))
    return _replace(text, matches, "") if matches else text


def _replace(text: Text, matches: list[re.Match[str]], replacement: str = REDACTED) -> Text:
    result = text.blank_copy()
    end = 0
    for match in matches:
        result.append_text(text[end : match.start()])
        result.append(replacement)
        end = match.end()
    result.append_text(text[end:])
    return result
