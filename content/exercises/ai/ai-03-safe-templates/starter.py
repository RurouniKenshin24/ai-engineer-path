from collections.abc import Mapping, Sequence


class MissingVariable(Exception):
    """Raised by render when the template uses names that values doesn't have."""

    def __init__(self, names: list[str]) -> None:
        super().__init__("missing template variables: " + ", ".join(names))
        self.names = names


def render(template: str, values: Mapping[str, object]) -> str:
    """Return the template with each {{name}} placeholder replaced by str(values[name]).

    Raise MissingVariable, naming every missing name once in order, if values lacks any of
    them; a key whose value is None, 0 or "" is not missing. Values are inserted as they are,
    never filled in again. The task gives the full rules.
    """
    raise NotImplementedError


def wrap_untrusted(text: str, tag: str = "document") -> str:
    """Return text between <tag> and </tag> lines, with its closing tags for tag escaped.

    Raise ValueError if tag is not a simple name. The task says what counts as a closing tag.
    """
    raise NotImplementedError


def few_shot(examples: Sequence[tuple[str, str]]) -> str:
    """Return an <examples> block holding each (input, output) pair in its own <example>.

    Escape closing tags for examples, example, input and output inside each input and output.
    Raise ValueError if there are no examples.
    """
    raise NotImplementedError
