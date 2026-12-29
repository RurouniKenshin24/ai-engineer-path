import re

# Given: the toy tokenizer from the Token budget exercise. Use it, and don't change it: the
# tests count tokens by the same rules. Whitespace costs nothing, so the tokens of texts joined
# by whitespace are the sum of their own tokens.
_PIECES = re.compile(r"([A-Za-z0-9]+)|\S")


def count_tokens(text: str) -> int:
    """Return how many tokens the toy tokenizer splits text into.

    A run of ASCII letters and digits costs one token per 4 characters, rounded up. Every
    other character costs one token, except whitespace, which costs nothing. Real tokenizers
    learn their pieces from data, and each model family has its own.
    """
    return sum((len(m[1]) + 3) // 4 if m[1] else 1 for m in _PIECES.finditer(text))


def chunk(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Split text into chunks of whole paragraphs, each within max_tokens.

    - Paragraphs are separated by blank lines: lines that are empty or hold only
      whitespace. Strip each paragraph's two ends and drop empty ones; keep the rest as it
      is, including single newlines and spaces at the ends of inner lines.
    - A paragraph over max_tokens is split into pieces of whole words (runs of
      non-whitespace) joined by single spaces, each holding as many words as fit; each piece
      then counts as a paragraph. A word of exactly max_tokens is a piece of its own; raise
      ValueError if one word alone is over max_tokens.
    - A chunk is its paragraphs joined by "\\n\\n". Add paragraphs to the current chunk, in
      order, while it stays within max_tokens; when the next one doesn't fit, start a new
      chunk.
    - A new chunk first repeats the previous chunk's last paragraphs: as many as fit in
      overlap_tokens, counted back from the end, stopping at the first that would take the
      overlap over overlap_tokens or leave no room for the paragraph that didn't fit.
    - Text with no paragraphs gives [].
    Raise ValueError unless max_tokens >= 1 and 0 <= overlap_tokens < max_tokens, even when
    the text is empty.
    """
    raise NotImplementedError


def build_context(chunks: list[tuple[str, str]], budget_tokens: int) -> tuple[str, list[str]]:
    """Return (context, ids): numbered sources that fit in budget_tokens.

    chunks holds (chunk_id, text) pairs, best first. Go through them in order:
    - skip a chunk whose id is already in the context;
    - otherwise make it the next source, numbered from 1, as the block "[n] text", if the
      block's tokens fit in what is left of the budget; if not, skip it and go on, as a
      later, shorter chunk may still fit.
    The context is the blocks joined by "\\n\\n" (the separators cost nothing), and ids[n - 1]
    is the id of source [n]. When nothing fits, return ("", []).
    Raise ValueError if budget_tokens is negative.
    """
    raise NotImplementedError


def check_citations(answer: str, source_count: int) -> list[int]:
    """Return the source numbers the answer cites, each once, in ascending order.

    A citation is a pair of square brackets around one or more whole numbers separated by
    commas, such as "[2]" or "[1, 3]"; spaces may stand around each number. Anything else in
    brackets, such as "[note]", "[2a]", "[]", "[1-3]", "[1 2]" or "[1,]", is not a citation
    and is ignored. An answer with no citations gives []. Raise ValueError if a cited number
    is not a source: below 1 or above source_count.
    """
    raise NotImplementedError
