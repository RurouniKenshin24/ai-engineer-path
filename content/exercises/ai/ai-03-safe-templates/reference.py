import re
from collections.abc import Mapping, Sequence

_PLACEHOLDER = re.compile(r"\{\{ *([A-Za-z_][A-Za-z0-9_]*) *\}\}")
_TAG_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_EXAMPLE_TAGS = ("examples", "example", "input", "output")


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
    used = dict.fromkeys(_PLACEHOLDER.findall(template))  # in order, without repeats
    missing = [name for name in used if name not in values]
    if missing:
        raise MissingVariable(missing)
    # One pass with a function: a value is never scanned again, and its backslashes stay.
    return _PLACEHOLDER.sub(lambda match: str(values[match[1]]), template)


def _escape_closing_tags(text: str, tag: str) -> str:
    """Replace the "<" of each closing tag for tag in text with "&lt;"."""
    # (?ai:...) matches the name in any ASCII case; nothing outside ASCII counts as a letter.
    closing = re.compile(rf"<(\s*/\s*(?ai:{re.escape(tag)}))(?![A-Za-z0-9_-])")
    return closing.sub(r"&lt;\1", text)


def wrap_untrusted(text: str, tag: str = "document") -> str:
    """Return text between <tag> and </tag> lines, with its closing tags for tag escaped.

    Raise ValueError if tag is not a simple name. The task says what counts as a closing tag.
    """
    if not _TAG_NAME.fullmatch(tag):
        raise ValueError(f"not a simple tag name: {tag!r}")
    return f"<{tag}>\n{_escape_closing_tags(text, tag)}\n</{tag}>"


def few_shot(examples: Sequence[tuple[str, str]]) -> str:
    """Return an <examples> block holding each (input, output) pair in its own <example>.

    Escape closing tags for examples, example, input and output inside each input and output.
    Raise ValueError if there are no examples.
    """
    if not examples:
        raise ValueError("a few-shot block needs at least one example")

    def escape(text: str) -> str:
        for tag in _EXAMPLE_TAGS:
            text = _escape_closing_tags(text, tag)
        return text

    lines = ["<examples>"]
    for given, expected in examples:
        lines += ["<example>", "<input>", escape(given), "</input>"]
        lines += ["<output>", escape(expected), "</output>", "</example>"]
    lines.append("</examples>")
    return "\n".join(lines)
