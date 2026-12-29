import re

# Given: a toy tokenizer and what wrapping a message in its role costs. Use them, and don't
# change them: the tests count tokens by these same rules.
TOKENS_PER_MESSAGE = 4
_PIECES = re.compile(r"([A-Za-z0-9]+)|\S")


def count_tokens(text: str) -> int:
    """Return how many tokens the toy tokenizer splits text into.

    A run of ASCII letters and digits costs one token per 4 characters, rounded up. Every
    other character costs one token, except whitespace, which costs nothing. Real tokenizers
    learn their pieces from data, and each model family has its own.
    """
    return sum((len(m[1]) + 3) // 4 if m[1] else 1 for m in _PIECES.finditer(text))


def conversation_tokens(messages: list[dict[str, str]]) -> int:
    """Return the tokens the messages use: each one's content plus TOKENS_PER_MESSAGE."""
    raise NotImplementedError


def fits(messages: list[dict[str, str]], limit: int) -> bool:
    """Return whether the messages use at most limit tokens."""
    raise NotImplementedError


def trim_to_fit(messages: list[dict[str, str]], limit: int) -> list[dict[str, str]]:
    """Return a new list that fits in limit tokens, without the oldest whole turns.

    A leading system message and the last turn are always kept; raise ValueError if they
    alone do not fit.
    """
    raise NotImplementedError


def estimate_cost(
    input_tokens: int, output_tokens: int, price_in_per_mtok: float, price_out_per_mtok: float
) -> float:
    """Return the cost in dollars, with each price in dollars per million tokens.

    Raise ValueError if any argument is negative.
    """
    raise NotImplementedError
