# Responses, stop reasons and state

## What comes back

A successful response carries four things:

- **The output:** usually a list rather than one string, because a reply
  can mix text, reasoning and tool calls. Find the text by its type, not
  its position. It sits in `content` blocks at Anthropic, in
  `choices[0].message.content` in OpenAI's Chat Completions, in `output`
  items in its Responses API, and in `candidates[0].content.parts` at
  Gemini. OpenAI's `output_text` is an SDK convenience, not a field of
  the JSON.
- **A stop reason:** why generation ended (below).
- **Usage:** the input and output token counts, which set the cost
  (topic 1, LLM fundamentals). The names differ: `input_tokens` and
  `output_tokens`, `prompt_tokens` and `completion_tokens`,
  `promptTokenCount` and `candidatesTokenCount`.
- **IDs:** the response's ID, and a request ID in a header. Log the
  request ID with every error: support teams ask for it.

## Stop reasons

Check the stop reason before you trust a reply. The common cases, as
named by Anthropic, OpenAI's Chat Completions and Gemini as of December
2026:

- **Finished:** `end_turn`, `stop`, `STOP`. Use the reply, but at OpenAI
  check the message's `refusal` field first: a refusal arrives with `stop`.
- **Hit the output limit:** `max_tokens`, `length`, `MAX_TOKENS`. The reply
  is cut off, so its JSON may not parse and a tool call may be incomplete.
  Raise the limit or ask for less, but never treat the reply as complete.
- **Matched a stop sequence:** `stop_sequence` at Anthropic; OpenAI and
  Gemini report it as a normal finish.
- **Wants a tool:** `tool_use` at Anthropic, `tool_calls` at OpenAI;
  Gemini reports `STOP`, so look for the calls themselves (topic 4,
  Structured output and tool use).
- **Blocked or declined:** `refusal`, `content_filter`, `SAFETY`. These
  arrive with HTTP status 200, so code that checks only for errors passes
  them on as answers.

OpenAI's Responses API reports these differently: a `status` of
`completed` or `incomplete`, with a reason such as `max_output_tokens` for
an incomplete one. Tool calls arrive as `function_call` items in a
completed response, and a refusal as a `refusal` content item. Other
values exist, and new ones appear, so handle an unknown stop reason as "not
known to be complete".

## Stateless and stateful

The classic chat APIs are stateless: the server keeps no conversation, so
every request carries the whole history, and your app decides what to keep,
trim or summarise. Each request is then simple to debug, and easy to move
to another model.

The big providers now offer server-side state too. As of December 2026,
OpenAI's Responses API can point a request at an earlier response with
`previous_response_id`, or attach it to a long-lived conversation object;
Google's Interactions API has `previous_interaction_id`; and Anthropic has
short-lived message threads in beta. You send only the new turn, and the
provider adds the rest.

Know its limits:

- **The history is still in the context.** The model has no memory, so the
  earlier turns are read on every request. OpenAI's docs say they are
  billed as input each time. Prompt caching, where it applies, makes them
  cheaper (topic 1).
- **Your data is stored.** OpenAI's Responses API stores responses unless
  you set `store` to false; check that against your privacy rules.
- **State can expire.** Anthropic says to plan for a thread to expire
  minutes after its last use, and to keep the conversation yourself.
- **It ties you to one provider.** The server's copy can't follow you.

A sound default: keep the conversation yourself, and treat server state as
an optimisation you can switch off.

Sources: [Anthropic stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons),
[Anthropic message threads](https://platform.claude.com/docs/en/build-with-claude/message-threads),
[OpenAI conversation state](https://developers.openai.com/api/docs/guides/conversation-state),
[OpenAI refusals](https://developers.openai.com/api/docs/guides/structured-outputs),
[Gemini finish reasons](https://aistudio.google.com/api-reference/generate-content),
[Gemini Interactions API](https://aistudio.google.com/docs/text-generation).
