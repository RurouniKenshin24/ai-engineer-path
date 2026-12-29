# The tool-call cycle

## One round trip

1. Send the conversation and the tool definitions.
2. The reply holds one or more calls, each with an ID, a tool name and
   arguments. Anthropic and OpenAI's Chat Completions also set a tool stop
   reason (`tool_use`, `tool_calls`; topic 2, Calling LLM APIs), but Gemini
   reports a normal `STOP`, so look for the calls themselves.
3. Your code validates each call and runs it.
4. Append the model's turn as it came, then the results, each tagged
   with the ID of its call.
5. Send the request again, with the same tools, and repeat until a reply
   holds no calls.

As of December 2026, the shapes differ in two places. The arguments are
JSON text in OpenAI's APIs, which you must parse and may find malformed,
and an already parsed object in Anthropic's `input` and Gemini's `args`.
The results go back as:

- **OpenAI Chat Completions:** one message per call, with role `tool`,
  its `tool_call_id` and a string `content`.
- **OpenAI Responses:** a `function_call_output` item per call, with its
  `call_id` and an `output`.
- **Anthropic:** one `user` message holding a `tool_result` block per call,
  each with its `tool_use_id`, its `content` and, for a failure, `is_error`.
  Results come before any text in that message.
- **Gemini generateContent:** a `user` turn holding a `functionResponse`
  part per call, with the call's `id`, the function's `name` and a
  `response` object.

**Send the model's turn back unchanged.** With reasoning on, a reply can
carry reasoning data next to its calls, and the next request must include
it. As of December 2026, Anthropic rejects edited or reordered thinking
blocks, Gemini 3 and later models reject a request whose function call
lost its thought signature, and OpenAI says reasoning items must be passed
back with the tool results. Append the whole response; a turn rebuilt from
its text and calls loses that data.

In code, with `call_model` and `run_tools` from your own adapter
(`run_tools` returns the result messages in the provider's format), the
cycle is a short loop. A real one also checks for cut-off or refused
replies (topic 2), and the cap keeps a confused model from looping
forever:

```python
def answer(messages, tools, call_model, run_tools, max_rounds=5):
    """Run tool calls until the model answers, or give up."""
    for _ in range(max_rounds):
        reply = call_model(messages, tools)
        messages.append(reply["message"])  # as it came
        if not reply["tool_calls"]:
            return reply["text"]
        messages.extend(run_tools(reply["tool_calls"]))
    raise RuntimeError(f"no answer after {max_rounds} rounds")
```

That loop is the seed of an agent; topic 11, Agents, adds budgets,
planning, memory and knowing when to stop.

## Parallel calls

A model can ask for several calls in one reply. As of December 2026,
OpenAI and Anthropic allow this by default, and Gemini supports it too.
You choose how to run them:

- **Independent, read-only calls** can run at the same time, so three
  lookups take as long as the slowest one.
- **Calls with side effects or an order between them** are safer one by
  one, in the order given. If an earlier call fails and you skip a later
  one, still send a result for it, marked as an error, such as "Not run:
  the previous call failed."

Either way, return one result for every call, all in the same request.
Anthropic's docs warn that splitting the results across separate messages
teaches the model to stop making parallel calls. Results are matched by
ID, though keeping the calls' order costs nothing. To turn parallel calls
off, set `parallel_tool_calls` to false at OpenAI, or
`disable_parallel_tool_use` inside Anthropic's `tool_choice`.

## Streaming

When you stream, a call's arguments can arrive in pieces (OpenAI and
Anthropic send deltas): collect them per call, and parse them only once
the provider marks the call complete.

Docs: [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling),
[Anthropic handle tool calls](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls),
[Anthropic parallel tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/parallel-tool-use),
[Anthropic thinking with tools](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/tool-use),
[Gemini function calling](https://aistudio.google.com/docs/function-calling?generate-content=true),
[Gemini thought signatures](https://aistudio.google.com/docs/thought-signatures?generate-content=true).
