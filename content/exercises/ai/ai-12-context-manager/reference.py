from collections.abc import Callable
from typing import Any

Message = dict[str, Any]

# Given: the text that replaces an old tool result, and the start of the summary message. Use
# them, and don't change them: the tests build their expected messages from the same strings.
STUB = "[Old result cleared; call the tool again if needed.]"
SUMMARY_PREFIX = "Summary of the earlier conversation:\n"


def fit_context(
    messages: list[Message],
    budget: int,
    count_tokens: Callable[[list[Message]], int],
    summarise: Callable[[list[Message]], str],
    *,
    keep_recent: int = 4,
) -> list[Message]:
    """Return a new list of messages that count_tokens puts within budget.

    Keep the system prompt and the last keep_recent messages as they are, moving the cut
    back so that a call and its results stay together. First stub the old part's tool
    results; if that isn't enough, replace the old part with one summary message. Raise
    ValueError if even that doesn't fit.
    """
    if count_tokens(messages) <= budget:
        return list(messages)

    first = 1 if messages and messages[0]["role"] == "system" else 0
    start = max(first, len(messages) - keep_recent)
    while start > first and messages[start]["role"] == "tool":
        start -= 1  # back past every result, to the message that made the calls
    system, old, recent = messages[:first], messages[first:start], messages[start:]

    cleared = [{**m, "content": STUB} if m["role"] == "tool" else m for m in old]
    fitted = system + cleared + recent
    if count_tokens(fitted) <= budget:
        return fitted

    if old:
        summary = {"role": "user", "content": SUMMARY_PREFIX + summarise(cleared)}
        fitted = [*system, summary, *recent]
        if count_tokens(fitted) <= budget:
            return fitted
    raise ValueError(f"the conversation does not fit in {budget} tokens, even summarised")
