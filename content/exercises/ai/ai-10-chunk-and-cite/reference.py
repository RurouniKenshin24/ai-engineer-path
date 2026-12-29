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


_BLANK_LINE = re.compile(r"\n[^\S\n]*\n\s*")
_CITATION = re.compile(r"\[ *([0-9]+ *(?:, *[0-9]+ *)*)\]")


def _split_long(paragraph: str, max_tokens: int) -> list[str]:
    """Split one paragraph into pieces of whole words, each within max_tokens."""
    pieces: list[str] = []
    words: list[str] = []
    used = 0
    for word in paragraph.split():
        cost = count_tokens(word)
        if cost > max_tokens:
            raise ValueError(f"the word {word[:20]!r} alone needs {cost} tokens")
        if words and used + cost > max_tokens:
            pieces.append(" ".join(words))
            words, used = [], 0
        words.append(word)
        used += cost
    pieces.append(" ".join(words))
    return pieces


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
    if max_tokens < 1:
        raise ValueError("max_tokens must be at least 1")
    if not 0 <= overlap_tokens < max_tokens:
        raise ValueError("overlap_tokens must be at least 0 and below max_tokens")

    paragraphs: list[str] = []
    for part in _BLANK_LINE.split(text):
        part = part.strip()
        if not part:
            continue
        if count_tokens(part) > max_tokens:
            paragraphs.extend(_split_long(part, max_tokens))
        else:
            paragraphs.append(part)

    chunks: list[list[str]] = []
    current: list[str] = []
    used = 0
    for paragraph in paragraphs:
        cost = count_tokens(paragraph)
        if current and used + cost > max_tokens:
            chunks.append(current)
            carried: list[str] = []
            carried_cost = 0
            for previous in reversed(current):
                extra = count_tokens(previous)
                if carried_cost + extra > overlap_tokens:
                    break
                if carried_cost + extra + cost > max_tokens:
                    break
                carried.insert(0, previous)
                carried_cost += extra
            current, used = carried, carried_cost
        current.append(paragraph)
        used += cost
    if current:
        chunks.append(current)
    return ["\n\n".join(parts) for parts in chunks]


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
    if budget_tokens < 0:
        raise ValueError("budget_tokens must not be negative")
    blocks: list[str] = []
    ids: list[str] = []
    left = budget_tokens
    for chunk_id, text in chunks:
        if chunk_id in ids:
            continue
        block = f"[{len(ids) + 1}] {text}"
        cost = count_tokens(block)
        if cost <= left:
            blocks.append(block)
            ids.append(chunk_id)
            left -= cost
    return "\n\n".join(blocks), ids


def check_citations(answer: str, source_count: int) -> list[int]:
    """Return the source numbers the answer cites, each once, in ascending order.

    A citation is a pair of square brackets around one or more whole numbers separated by
    commas, such as "[2]" or "[1, 3]"; spaces may stand around each number. Anything else in
    brackets, such as "[note]", "[2a]", "[]", "[1-3]", "[1 2]" or "[1,]", is not a citation
    and is ignored. An answer with no citations gives []. Raise ValueError if a cited number
    is not a source: below 1 or above source_count.
    """
    cited: set[int] = set()
    for match in _CITATION.finditer(answer):
        cited.update(int(number) for number in match[1].split(","))
    wrong = sorted(n for n in cited if not 1 <= n <= source_count)
    if wrong:
        raise ValueError(f"cites {wrong}, but there are {source_count} sources")
    return sorted(cited)
