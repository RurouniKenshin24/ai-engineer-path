from collections.abc import Callable
from typing import Any

# Given: the error parse_json raises. The tests create and catch it, so keep it as it is.


class ParseError(ValueError):
    """A model's reply could not be parsed.

    text is the whole reply, unchanged, kept for logs and for a retry or a fallback.
    """

    def __init__(self, message: str, text: str) -> None:
        super().__init__(message)
        self.text = text


class Step:
    """One stage of a chain: a function from one value to the next.

    Step(fn, name=None) wraps any callable that takes one argument. name defaults to
    fn.__name__, or to the name of fn's class (type(fn).__name__) for a callable with no
    __name__, such as an object with a __call__ method. A non-callable fn raises TypeError.
    invoke(value) returns fn(value).

    a | b is a new Step that runs a, then b on a's output; its name is "a.name | b.name", so
    a | b | c is named "a | b | c" however it is grouped. Either side may be a plain callable,
    which becomes a Step first (so plain_function | step works too). Anything else on either
    side raises TypeError: return NotImplemented and Python raises it for you. Neither a nor b
    is changed, each part runs once per invoke, and an exception from any step comes out
    unchanged and stops the steps after it.
    """

    def __init__(self, fn: Callable[[Any], Any], name: str | None = None) -> None:
        raise NotImplementedError

    def invoke(self, value: Any) -> Any:
        """Run the step on value and return its output."""
        raise NotImplementedError

    def __or__(self, other: Any) -> "Step":
        """self | other: run self, then other."""
        raise NotImplementedError

    def __ror__(self, other: Any) -> "Step":
        """other | self, when other is not a Step: run other, then self."""
        raise NotImplementedError


def prompt(template: str, system: str | None = None) -> Step:
    """Return a Step, named "prompt", that turns a dict of variables into chat messages.

    The user message is template filled with template.format_map(variables): fields are
    {name}, doubled braces ({{ and }}) stand for literal ones, values are turned into text as
    str.format does and inserted as they are, never filled again, and extra variables are
    ignored. A missing variable raises KeyError. If system is given (a non-empty string), a
    system message with that text, used as it is (not as a template), comes first. Each call
    returns a new list of new dicts:
    [{"role": "system", "content": system}, {"role": "user", "content": filled}].
    The variables are not changed.
    """
    raise NotImplementedError


def parse_json(text: str) -> dict[str, Any]:
    """Return the JSON object in a model's reply.

    Whitespace around the reply is ignored. If the reply starts with ``` (a Markdown code
    fence), drop its first line, whatever tag follows the backticks (json, JSON or none), and
    a closing ``` at the end if there is one. Nothing else is removed: text before or after
    the JSON, before the opening fence or after the closing one makes the reply invalid. Raise
    ParseError("reply is not valid JSON", text) if what is left is not valid JSON, and
    ParseError("reply is not a JSON object", text) if it is valid JSON but not an object (a
    list, a string, a number or null). In both, text is the whole reply, unchanged, with its
    surrounding whitespace.
    """
    raise NotImplementedError


def with_fallback(
    primary: Step | Callable[[Any], Any],
    fallback: Step | Callable[[Any], Any],
    *,
    on: tuple[type[BaseException], ...] = (Exception,),
) -> Step:
    """Return a Step that runs primary, and runs fallback on the same input if primary fails.

    Only an exception that is an instance of a class in on (by default any Exception, so not
    KeyboardInterrupt) falls back; any other is raised at once, unchanged, without calling
    fallback. If fallback fails too, its own exception is raised, with the primary's exception
    as its __context__, as Python sets it when fallback is called inside the except block.
    Either argument may be a Step or a plain callable; anything else raises TypeError when
    with_fallback is called. The name is "with_fallback(primary.name, fallback.name)".
    """
    raise NotImplementedError
