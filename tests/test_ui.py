import io
import sys

import pytest
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from aep import render, setup_flow
from aep.ai.base import Citation
from aep.ai.capabilities import MODEL_PICKS
from aep.ai.redact import strip_controls
from aep.errors import Cancelled
from aep.ui import RichUI


def test_rich_ui_writes_to_stdout_as_it_is_at_write_time(monkeypatch):
    ui = RichUI()
    later = io.StringIO()
    monkeypatch.setattr(sys, "stdout", later)
    ui.show(Text("hello"))
    assert later.getvalue() == "hello\n"


def test_choose_returns_the_index_of_the_numbered_option(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("7\n2\n"))
    assert RichUI().choose("Which one?", ["[1, 2]", "[2]"]) == 1
    out = capsys.readouterr().out
    assert "1. [1, 2]" in out and "2. [2]" in out  # brackets are not read as markup


def test_enter_takes_the_default_choice_which_the_prompt_shows(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    assert RichUI().choose("Which model?", ["a", "b", "c"], default=1) == 1
    assert "Your choice (2):" in capsys.readouterr().out


def test_without_a_default_enter_asks_again(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n3\n"))
    assert RichUI().choose("Which one?", ["a", "b", "c"]) == 2


def setup_options(provider: str) -> list[str]:
    """The model question's options, as setup builds them."""
    return [setup_flow._pick_label(pick) for pick in MODEL_PICKS[provider]] + [
        setup_flow.ANOTHER_MODEL
    ]


def listing_at(width: int, options: list[str], monkeypatch) -> list[str]:
    """The lines RichUI.choose prints at this terminal width, the question and the prompt
    left out, each without trailing spaces."""
    monkeypatch.setattr(sys, "stdin", io.StringIO("1\n"))
    out = io.StringIO()
    RichUI(Console(file=out, width=width, color_system=None)).choose("Which model?", options)
    lines = [line.rstrip() for line in out.getvalue().splitlines()]
    assert lines[0] == "Which model?" and lines[-1].startswith("Your choice")
    return lines[1:-1]


def test_setups_model_picks_wrap_under_their_text_at_80_columns(monkeypatch):
    assert listing_at(80, setup_options("anthropic"), monkeypatch) == [
        "  1. Budget: claude-haiku-5-5 ($0.10 / $0.50 per million tokens in / out;",
        "     prompts up to 100K tokens)",
        "  2. Default: claude-sonnet-5-6 ($2 / $10 per million tokens in / out)",
        "  3. Premium: claude-opus-5-6 ($4 / $20 per million tokens in / out; needs",
        "     30-day data retention, which standard accounts have)",
        "  4. Another model (type its name)",
    ]


@pytest.mark.parametrize("provider", ["anthropic", "openai", "openrouter", "gemini"])
def test_every_providers_picks_read_cleanly_at_80_columns(monkeypatch, provider):
    options = setup_options(provider)
    lines = listing_at(80, options, monkeypatch)

    assert all(len(line) <= 80 for line in lines)
    starts = [line for line in lines if not line.startswith("     ")]
    assert [line[:5] for line in starts] == [f"  {n}. " for n in range(1, len(options) + 1)]
    assert " ".join(" ".join(lines).split()) == " ".join(
        f"{n}. {option}" for n, option in enumerate(options, start=1)
    )


def test_a_wide_terminal_shows_each_option_on_one_line_as_before(monkeypatch):
    options = setup_options("anthropic")
    assert listing_at(200, options, monkeypatch) == [
        f"  {n}. {option}" for n, option in enumerate(options, start=1)
    ]


def test_ten_or_more_options_line_up_their_numbers(monkeypatch):
    lines = listing_at(80, [f"Option {n}" for n in range(1, 12)], monkeypatch)
    assert lines[0] == "   1. Option 1" and lines[10] == "  11. Option 11"


def test_confirm_and_ask_text(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\nO(1)\n"))
    ui = RichUI()
    assert ui.confirm("Move on?") is True
    assert ui.ask_text("Your answer") == "O(1)"


def test_stream_markdown_returns_the_full_text(capsys):
    assert RichUI().stream_markdown(iter(["# Title\n", "Some ", "text."])) == "# Title\nSome text."
    assert "Some text." in capsys.readouterr().out


class InterruptedStream:
    """Sends one chunk, then Ctrl+C arrives; records whether it was closed."""

    def __init__(self) -> None:
        self.sent = 0
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self) -> str:
        self.sent += 1
        if self.sent == 1:
            return "Partial "
        raise KeyboardInterrupt

    def close(self) -> None:
        self.closed = True


def test_ctrl_c_during_a_stream_cancels_and_closes_it(capsys):
    stream = InterruptedStream()
    with pytest.raises(Cancelled):
        RichUI().stream_markdown(stream)
    assert stream.closed
    assert "(cancelled)" in capsys.readouterr().out


# --- Terminal control sequences from model text and web pages --------------------------------

# A clipboard write (OSC 52, ended by BEL), a screen clear (CSI 2J) and a window title (OSC 0).
CLIPBOARD = "\x1b]52;c;ZWNobyBoaQ==\x07"
CLEAR = "\x1b[2J"
TITLE = "\x1b]0;owned\x1b\\"


def plain_ui() -> tuple[RichUI, io.StringIO]:
    """A RichUI that writes no escape sequence of its own: any ESC in its output came in."""
    out = io.StringIO()
    return RichUI(Console(file=out, width=80, color_system=None)), out


def test_strip_controls_keeps_line_breaks_and_tabs():
    text = f"a{CLIPBOARD}b\tc\n{CLEAR}d\r\x7f\x9be\x00"
    assert strip_controls(text) == "a]52;c;ZWNobyBoaQ==b\tc\n[2Jde"


def test_a_streamed_answer_sends_no_control_sequence_to_the_terminal():
    ui, out = plain_ui()

    shown = ui.stream_markdown(iter([f"Sure {CLIPBOARD}thing", f" {CLEAR}and{TITLE} done.\n"]))

    for control in ("\x1b", "\x07", "\x9b"):
        assert control not in out.getvalue() and control not in shown
    assert "done." in out.getvalue()


def test_text_and_strings_shown_lose_their_control_sequences():
    ui, out = plain_ui()

    ui.show(Text(f"red {CLEAR}text", style="red"))
    ui.show(f"plain {CLIPBOARD}string")
    ui.show(Panel(f"in a {TITLE}panel"))

    assert "\x1b" not in out.getvalue() and "\x07" not in out.getvalue()
    assert "red [2Jtext" in out.getvalue() and "in a ]0;owned\\panel" in out.getvalue()


def test_citations_and_notes_lose_their_control_sequences():
    ui, out = plain_ui()
    page = Citation(f"https://pages.example/{CLIPBOARD}x", f"A title {CLEAR}{TITLE}")

    ui.show(render.sources_and_notes([page], [f"A note {CLEAR}"]))

    assert "\x1b" not in out.getvalue() and "\x07" not in out.getvalue()
    assert "https://pages.example/]52;c;ZWNobyBoaQ==x" in out.getvalue()


@pytest.mark.parametrize(
    "text",
    [
        f"See [the docs](https://docs.example/{CLIPBOARD}{CLEAR}page).",
        f"See [the docs](<https://docs.example/{CLIPBOARD}{CLEAR}page>).",
        f"# A {CLEAR}heading\n\nUse `a{CLIPBOARD}b`.\n\n```python\nx = 1  {CLEAR}\n```",
    ],
)
def test_model_markdown_on_a_colour_terminal_carries_no_control_sequence(text):
    # Rich writes its own escapes here, for colour and links, so look for the sequences sent.
    out = io.StringIO()
    ui = RichUI(Console(file=out, width=80, force_terminal=True, color_system="truecolor"))

    ui.show(render.markdown(text))
    ui.stream_markdown(iter([text]))

    assert "\x1b]52" not in out.getvalue() and CLEAR not in out.getvalue()
