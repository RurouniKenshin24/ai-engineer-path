import json
import random
import re
import unicodedata

# A record is one training conversation: {"messages": [{"role": ..., "content": ...}, ...]},
# with the roles "system" (optional, first), "user" and "assistant".
type Record = dict[str, list[dict[str, str]]]

# Given: a toy tokenizer and what wrapping a message in its role costs. Use them, and don't
# change them: the tests count tokens by these same rules. A record's tokens are the sum, over
# its messages, of TOKENS_PER_MESSAGE plus count_tokens of the message's content.
TOKENS_PER_MESSAGE = 4
_PIECES = re.compile(r"([A-Za-z0-9]+)|\S")


def count_tokens(text: str) -> int:
    """Return how many tokens the toy tokenizer splits text into.

    A run of ASCII letters and digits costs one token per 4 characters, rounded up. Every
    other character costs one token, except whitespace, which costs nothing. Real tokenizers
    learn their pieces from data, and each model family has its own.
    """
    return sum((len(m[1]) + 3) // 4 if m[1] else 1 for m in _PIECES.finditer(text))


def to_chat_records(pairs: list[tuple[str, str]], system: str | None) -> list[Record]:
    """Return one record per (question, answer) pair, in the same order.

    Each record holds a system message with the text system (left out when system is None),
    then the question as a user message and the answer as an assistant message. The text is
    copied as it is. Every record gets message dicts and a list of its own.
    """
    records: list[Record] = []
    for question, answer in pairs:
        messages = [] if system is None else [{"role": "system", "content": system}]
        messages.append({"role": "user", "content": question})
        messages.append({"role": "assistant", "content": answer})
        records.append({"messages": messages})
    return records


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _tokens(record: Record) -> int:
    return sum(TOKENS_PER_MESSAGE + count_tokens(m["content"]) for m in record["messages"])


def _duplicate_key(record: Record) -> tuple[tuple[str, str], ...]:
    return tuple((m["role"], " ".join(m["content"].casefold().split())) for m in record["messages"])


def clean(records: list[Record], max_tokens: int) -> list[Record]:
    """Return new, cleaned records, in their original order, leaving the input unchanged.

    - Normalise every message's content: Unicode NFC, "\\r\\n" and "\\r" turned into "\\n",
      whitespace stripped from both ends. Whitespace inside the text stays as it is.
    - Drop a record if any of its messages is empty once normalised.
    - Drop a record whose normalised tokens exceed max_tokens.
    - Drop a record that duplicates one kept earlier: the same roles in the same order, with
      contents equal once case is ignored (str.casefold) and every run of whitespace counts
      as one space. The first one is kept, as it is spelled.
    """
    kept: list[Record] = []
    seen: set[tuple[tuple[str, str], ...]] = set()
    for record in records:
        messages = [
            {"role": m["role"], "content": _normalise(m["content"])} for m in record["messages"]
        ]
        candidate: Record = {"messages": messages}
        if not all(m["content"] for m in messages) or _tokens(candidate) > max_tokens:
            continue
        key = _duplicate_key(candidate)
        if key not in seen:
            seen.add(key)
            kept.append(candidate)
    return kept


def split(
    records: list[Record], validation_share: float, seed: int
) -> tuple[list[Record], list[Record]]:
    """Return (training, validation): a random split of records, repeatable by seed.

    Validation gets round(len(records) * validation_share) records, chosen at random with a
    generator of your own seeded with seed, so the global random generator is untouched. Both
    lists keep the records in their original order, and the list passed in is left unchanged.
    Raise ValueError unless 0 <= validation_share < 1.
    """
    if not 0 <= validation_share < 1:
        raise ValueError(f"validation_share must be from 0 up to 1, got {validation_share}")
    size = round(len(records) * validation_share)
    chosen = set(random.Random(seed).sample(range(len(records)), size))
    training = [r for i, r in enumerate(records) if i not in chosen]
    validation = [r for i, r in enumerate(records) if i in chosen]
    return training, validation


def estimate_training_cost(
    records: list[Record], epochs: int, price_per_mtok: float
) -> tuple[int, float]:
    """Return (training_tokens, cost_in_dollars) for a tuning job that trains on records.

    Pass the training set, not the validation set. Each epoch trains on every token once, so
    training_tokens is the records' tokens times epochs, with every message counted, system
    and user included. price_per_mtok is in dollars per million training tokens; the cost is
    not rounded. Raise ValueError if epochs is below 1 or price_per_mtok is negative.
    """
    if epochs < 1:
        raise ValueError(f"epochs must be at least 1, got {epochs}")
    if price_per_mtok < 0:
        raise ValueError(f"price_per_mtok must not be negative, got {price_per_mtok}")
    training_tokens = sum(_tokens(r) for r in records) * epochs
    return training_tokens, training_tokens * price_per_mtok / 1_000_000


def to_jsonl(records: list[Record]) -> str:
    """Return the records as JSON Lines: one JSON object per line, each line ending in "\\n".

    Non-ASCII characters are written as they are, not as \\u escapes. No records give "".
    """
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
