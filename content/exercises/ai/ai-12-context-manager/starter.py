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

    Messages are dicts, oldest first, each with a "role" and a "content" string. An
    "assistant" message may hold "tool_calls", a list of {"id", "name", "arguments"} dicts,
    and its results follow it at once, one "tool" message per call, each with the
    "tool_call_id" of its call.

    - If count_tokens(messages) <= budget, return a copy of the list as it is.
    - Otherwise split the messages into three parts. The system prompt is the first message
      if its role is "system". The recent part is the last keep_recent messages after it;
      if that part would start with a "tool" message, move its start back to the assistant
      message that made the call, so that a call and all its results stay on one side. The
      old part is everything in between.
    - Step 1: replace the content of every "tool" message in the old part with STUB, in a
      copy that keeps its other keys. If system prompt + old part + recent part now fits,
      return it.
    - Step 2: only if it is still over budget and the old part isn't empty, call
      summarise(old part with its results stubbed) once, and put one message,
      {"role": "user", "content": SUMMARY_PREFIX + summary}, in place of the old part. If
      system prompt + summary + recent part fits, return it.
    - Otherwise raise ValueError.

    The system prompt and the recent part are never changed. Leave the list passed in, and
    every message in it, unchanged.
    """
    raise NotImplementedError
