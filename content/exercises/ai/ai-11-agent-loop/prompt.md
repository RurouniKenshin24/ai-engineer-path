# Agent loop

Your team is building a research assistant. It answers a question by searching, keeping notes and
reading them back, and the model decides which of those to do next, one step at a time. The code
around the model is the agent loop: call the model, run the tools it asks for, send back what they
returned, and repeat until it answers. That loop must also know when to give up. A confused model
can search for the same thing forever, and every step resends the whole conversation, so a run
that never ends also never stops costing money. So the loop has two limits, a number of model
calls and a token budget, and it reports which one stopped it. And when the model asks for a tool
that doesn't exist, or a tool fails, the loop doesn't crash: it sends the error back as that
call's result, so that the model can try another way.

An adapter turns each provider's reply into the simple shapes below, and your conversation back
into the provider's format, so the loop itself works with any model.

## Task

The starter gives you three dataclasses; use them as they are. `ToolCall(id, name, arguments)` is
one tool call: `arguments` is a dict, already parsed. `Reply(text, tool_calls, tokens)` is what the
model returns for one request: `tool_calls` is a tuple of `ToolCall`s, empty when the reply is the
final answer, and `tokens` is what that call used, its input plus its output. `AgentResult(answer,
stopped, steps, tokens, messages)` is how a run ended.

Write `run_agent(model, tools, task, *, max_steps, max_tokens)`. `model` is a function that takes
the conversation so far, a list of message dicts, and returns a `Reply`; it already knows the
tools' definitions. `tools` maps each tool's name to a function that takes the call's arguments
as keyword arguments and returns a string. `max_steps` caps the model calls, and `max_tokens` is
the token budget for the whole run, summed over every call. It is not a per-reply output limit,
which some APIs also call `max_tokens`.

The conversation starts as `[{"role": "user", "content": task}]`. Then, step by step:

1. Before each model call, stop with `"max_steps"` if `max_steps` calls have been made already.
   Otherwise, stop with `"budget"` if the calls so far have used `max_tokens` tokens or more.
2. Call `model(messages)` and add the reply's `tokens` to the total.
3. Append `{"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls}`, with the
   reply's tuple as it is, even when it is empty.
4. If the reply has no tool calls, it is the final answer. Return its text, even `""`, with
   `stopped` `"answer"`. This holds even if this call took the total past `max_tokens`: the tokens
   are spent either way.
5. Otherwise run each call, in order, and append one result per call: `{"role": "tool",
   "tool_call_id": call.id, "name": call.name, "content": ..., "is_error": ...}`.
   - A name that is not in `tools` gives `is_error` `True` and the content `"unknown tool
     'browse'; available tools: "` followed by the tools' names, sorted and joined by `", "`.
   - Otherwise call `tools[call.name](**call.arguments)`. Its string is the content, and
     `is_error` is `False`. If it raises an exception, the content is the exception's type name
     and message, as in `"LookupError: no page 'Heron'"`, and `is_error` is `True`. Wrong argument
     names raise a `TypeError`, which is handled the same way.
   - Catch only exceptions derived from `Exception`, so that `KeyboardInterrupt` still stops the
     program, and don't catch errors from the model: retrying those is the adapter's job.
   - One call's failure never stops the calls after it.
   - Passing the raw message on keeps the exercise simple; in production, map exceptions to
     messages that leave out internals such as paths and keys.

The tools of the last allowed step still run, so every call in the conversation has its result
and a run that was stopped can be inspected, or resumed with a bigger budget.

`AgentResult` holds the answer, or `None` for a run that was stopped; `stopped`, one of
`"answer"`, `"max_steps"` and `"budget"`; `steps`, the number of model calls made; `tokens`, their
total; and `messages`, the whole conversation. Raise `ValueError` if `max_steps` or `max_tokens`
is less than 1, without calling the model.

Because the budget is checked between calls, a run can end above `max_tokens`, by up to one call.
You learn what a call cost only once it returns, so any budget checked between calls works this
way: set it with some headroom.

## Examples

```python
notes = []

def search(query):
    if "kestrel" in query.lower():
        return "Kestrel 2 shipped in March 2026 with a 40-hour battery."
    return f"No results for {query!r}."

def add_note(text):
    notes.append(text)
    return f"Saved note {len(notes)}."

tools = {"search": search, "add_note": add_note}

# A scripted stand-in for a real model: it ignores the messages and replies in turn.
replies = iter([
    Reply("Let me look.", (ToolCall("c1", "search", {"query": "Kestrel battery"}),), 300),
    Reply("", (ToolCall("c2", "browse", {"url": "https://example.com"}),
               ToolCall("c3", "add_note", {"text": "Kestrel 2: 40-hour battery"})), 450),
    Reply("The Kestrel 2's battery lasts about 40 hours.", (), 520),
])

def model(messages):
    return next(replies)

result = run_agent(model, tools, "How long does the Kestrel 2 battery last?",
                   max_steps=5, max_tokens=2000)
# result.answer == "The Kestrel 2's battery lasts about 40 hours."
# result.stopped == "answer", result.steps == 3, result.tokens == 1270
# The model's third request ended with these two results:
# {"role": "tool", "tool_call_id": "c2", "name": "browse",
#  "content": "unknown tool 'browse'; available tools: add_note, search", "is_error": True}
# {"role": "tool", "tool_call_id": "c3", "name": "add_note",
#  "content": "Saved note 1.", "is_error": False}
```

With the same three replies but `max_tokens=700`, the run makes two calls (300, then 450), sees
that 750 tokens are spent before the third, and returns `AgentResult(None, "budget", 2, 750,
messages)`, whose messages end with the two results above. With `max_steps=2` and a large budget,
it returns `stopped` `"max_steps"` after the same two calls.

## Constraints

- `tools` holds 1 to 20 tools, and each returns a string. A reply holds at most 20 tool calls,
  and `tokens` is at least 0.
- `max_steps` is at most 100.
