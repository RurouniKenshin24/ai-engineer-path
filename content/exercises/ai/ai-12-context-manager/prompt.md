# Context manager

Your team's coding agent works on a task for dozens of steps: it reads files, searches the code,
runs the tests, edits, and runs them again. Every tool result stays in the conversation and goes
back to the model on every step, so each request is bigger than the last: it costs more, it takes
longer, and in the end it no longer fits the model's context window. Before each model call, the
harness around the agent must bring the conversation within a token budget, and lose as little as
it can on the way.

It works cheapest first. Old tool results are most of an agent's context and the easiest part to
give up: the agent has usually written down what it learned from them in its own later messages,
and it can call the tool again if it needs the details. So the first step replaces each old result
with a short stub, and keeps the call, so that the model still sees what it did. Only if that is
not enough does the second step pay for a model call that summarises the old messages. The system
prompt and the most recent messages are never touched: they hold the agent's instructions and
what it is doing right now. A real harness often keeps the first user message, the task, as well;
as of December 2026, OpenHands' default condenser has a `keep_first` setting for this. Here the
summary has to carry the task, and the recent part counts messages, not turns.

One rule holds throughout: a tool call and its results are never separated. Provider APIs match
each result to its call by ID, and Anthropic's API, for one, rejects a request in which a call is
not followed directly by its results. So wherever the line between old and recent messages falls,
a call and all its results end up on the same side of it.

## Task

The starter gives you two strings, `STUB` and `SUMMARY_PREFIX`; use them as they are. A message is
a dict with a `"role"` (`"system"`, `"user"`, `"assistant"` or `"tool"`) and a `"content"` string.
An `"assistant"` message may also hold `"tool_calls"`, a list of calls, each a dict with an
`"id"`, a `"name"` and `"arguments"`. The results of a message's calls follow it directly, one
`"tool"` message per call, each with the `"tool_call_id"` of its call.

The harness passes in two functions, as it would pass in a model's tokenizer and a summarising
model call; the tests pass in fakes:

- `count_tokens(messages)` returns the tokens a list of messages would use in a request.
- `summarise(messages)` returns a summary of those messages, as a string.

Write `fit_context(messages, budget, count_tokens, summarise, *, keep_recent=4)`:

- If `count_tokens(messages)` is at most `budget`, return a copy of the list as it is.
- Otherwise, split the messages into three parts:
  - The **system prompt** is the first message, if its role is `"system"`.
  - The **recent part** is the last `keep_recent` messages after the system prompt, or all of
    them if there are fewer. If it would start with a `"tool"` message, move its start back, past
    every result, to the assistant message that made those calls.
  - The **old part** is every message in between.
- **Step 1.** In the old part, replace the content of every `"tool"` message with `STUB`, in a copy
  that keeps the message's other keys, such as `"tool_call_id"`. Keep the assistant messages that
  made the calls as they are. If the system prompt, the old part and the recent part now fit in
  `budget`, return them, in that order.
- **Step 2.** Only if they still don't fit, and the old part isn't empty, call `summarise` once,
  with the old part as step 1 left it, and put a single message,
  `{"role": "user", "content": SUMMARY_PREFIX + summary}`, where the old part was. If the system
  prompt, the summary and the recent part fit, return them.
- Otherwise raise `ValueError`.

The system prompt and the recent part are never changed. Return a new list, and leave the list
passed in, and every message in it, unchanged.

## Examples

```python
def count_tokens(messages):
    """A toy counter: 1 per message, 1 per word, 3 per tool call."""
    return sum(
        1 + len(m["content"].split()) + 3 * len(m.get("tool_calls", []))
        for m in messages
    )

def summarise(messages):
    return "The tests failed: api.py uses os without importing it."  # 9 words

run_tests = {"id": "c1", "name": "run", "arguments": {"command": "pytest"}}
read_api = {"id": "c2", "name": "read_file", "arguments": {"path": "api.py"}}
chat = [
    {"role": "system", "content": "You are a coding agent."},                      # 6
    {"role": "user", "content": "Make the tests pass."},                           # 5
    {"role": "assistant", "content": "", "tool_calls": [run_tests]},               # 4
    {"role": "tool", "tool_call_id": "c1", "content": "FAILED test_api " * 15},    # 31
    {"role": "assistant", "content": "", "tool_calls": [read_api]},                # 4
    {"role": "tool", "tool_call_id": "c2", "content": "import json"},              # 3
    {"role": "assistant", "content": "api.py uses os but never imports it."},      # 8
    {"role": "user", "content": "Then add the import."},                           # 5
]
```

With `keep_recent=3`, the last three messages start with the result of `c2`, so the recent part
starts one message earlier, at the call that asked for it: those four messages use 20 tokens. The
old part is the user's task, the call `c1` and its 31-token result.

```python
fit_context(chat, 66, count_tokens, summarise, keep_recent=3)
# a copy of all eight messages: they use 66 tokens

fit_context(chat, 45, count_tokens, summarise, keep_recent=3)
# the same eight, except that the result of c1 now has the content STUB (10 tokens): 45 tokens

fit_context(chat, 44, count_tokens, summarise, keep_recent=3)
# [chat[0],
#  {"role": "user", "content": SUMMARY_PREFIX + "The tests failed: api.py uses os without "
#                                               "importing it."},
#  chat[4], chat[5], chat[6], chat[7]]: 6 + 15 + 20 = 41 tokens.
# summarise was called once, with chat[1], chat[2] and the stubbed result of c1.

fit_context(chat, 40, count_tokens, summarise, keep_recent=3)  # raises ValueError
```

## Constraints

- Only the first message can have the role `"system"`. Every call has exactly one result, and the
  results of an assistant message's calls follow it directly, before any other message.
- A conversation has at most 500 messages.
- `budget` is at least 0, `keep_recent` is at least 1, and `count_tokens([])` is 0.
