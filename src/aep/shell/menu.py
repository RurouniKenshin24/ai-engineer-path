"""Picking a choice in shortcuts.choice's menu by typing its number.

The stock menu binds the keys 1 to 9 only, one choice each. These bindings read a number of
any length and take priority over the stock ones.
"""

from collections.abc import Callable

from prompt_toolkit.application import Application
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.widgets import RadioList

_DIGITS = "0123456789"
_PAUSE = 1.0  # seconds: a digit typed later than this starts a new number


def _select(app: Application, index: int) -> None:
    """Move the open menu's selection, as its own number keys do.

    shortcuts.choice has no public way to do this, so this is the one place that reaches into
    prompt_toolkit: the menu is the RadioList that draws the focused control, and its position
    is private. A test pins both.
    """
    menu: RadioList = app.layout.current_control.text.__self__
    menu._selected_index = index
    menu.current_value = menu.values[index][0]


def number_keys(count: int, clock: Callable[[], float]) -> KeyBindings:
    """Digit keys for a menu of `count` choices. One set of bindings serves one menu."""
    typed, typed_at = "", 0.0
    bindings = KeyBindings()

    def on_digit(event: KeyPressEvent) -> None:
        nonlocal typed, typed_at
        now = clock()
        previous = event.previous_key_sequence
        if now - typed_at > _PAUSE or not (previous and previous[-1].key in _DIGITS):
            typed = ""
        typed_at = now
        # The longer number if there is such a choice, else this digit on its own.
        for number in (typed + event.data, event.data):
            if 1 <= int(number) <= count:
                typed = number
                try:
                    _select(event.app, int(number) - 1)
                except Exception as error:  # noqa: BLE001 (raised in a key binding, it would hang)
                    event.app.exit(exception=error)
                return
        typed = ""

    for digit in _DIGITS:
        bindings.add(digit, eager=True)(on_digit)
    return bindings
