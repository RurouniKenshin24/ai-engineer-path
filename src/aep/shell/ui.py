"""ShellUI: RichUI output, with questions asked through prompt_toolkit.

Inside the shell, prompt_toolkit owns the terminal's input, so questions use it too:
choices are picked with the arrow keys, or by typing the choice's number, then Enter.
Ctrl+C raises KeyboardInterrupt, which the shell's dispatch shows as "(cancelled)".
"""

import textwrap
import time
from collections.abc import Callable, Sequence

from prompt_toolkit import shortcuts
from prompt_toolkit.application import get_app
from prompt_toolkit.styles import Style
from rich.console import Console

from aep.shell.menu import number_keys
from aep.ui import RichUI

# Named colours and attributes only, so it reads on dark and light terminals alike.
_CHOICE_STYLE = Style.from_dict({"selected-option": "bold ansicyan", "number": "dim"})

# Columns shortcuts.choice puts before a label (padding, "❯", space, " 1. ") and after it.
_LABEL_INDENT, _MENU_MARGINS = 6, 4


def _wrapped(label: str) -> Callable[[], str]:
    """The label, word-wrapped to the terminal and indented under its first line.

    shortcuts.choice cuts long lines off, but calls a callable label on every render, so
    this also follows a resize.
    """

    def text() -> str:
        columns = get_app().output.get_size().columns
        width = max(1, columns - _MENU_MARGINS - _LABEL_INDENT)  # textwrap refuses 0
        lines = [
            part
            for line in label.split("\n")
            # Hyphens stay whole: a choice can be a command-line flag or a model name.
            for part in textwrap.wrap(line, width, break_on_hyphens=False) or [""]
        ]
        return ("\n" + " " * _LABEL_INDENT).join(lines)

    return text


class ShellUI(RichUI):
    def __init__(
        self, console: Console | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        super().__init__(console)
        self._clock = clock  # times the pause between the digits of a choice's number

    def confirm(self, question: str, *, default: bool = False) -> bool:
        suffix = " [Y/n] " if default else " [y/N] "
        while True:
            answer = shortcuts.prompt(question + suffix).strip().lower()
            if not answer:
                return default
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False

    def choose(self, question: str, options: Sequence[str], *, default: int | None = None) -> int:
        # Plain-string labels are shown as typed: brackets in code stay brackets. The default
        # starts selected (the first option when there is none), so Enter takes it.
        return shortcuts.choice(
            question,
            options=[(index, _wrapped(label)) for index, label in enumerate(options)],
            default=default,
            style=_CHOICE_STYLE,
            symbol="❯",
            key_bindings=number_keys(len(options), self._clock),
        )

    def ask_text(self, prompt: str) -> str:
        return shortcuts.prompt(f"{prompt}: ")

    def ask_multiline(self, prompt: str) -> str:
        # shortcuts.prompt is a new session each time, with no history file: pasted resume
        # text never reaches the shell's.
        try:
            return shortcuts.prompt(f"{prompt} (finish with Esc then Enter)\n", multiline=True)
        except EOFError:  # Ctrl+D with nothing typed
            return ""
