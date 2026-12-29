# Streaming

Without streaming, the response arrives only when the whole reply is
written. With streaming on, the server sends the reply in pieces as the
model produces them, so a person starts reading after the time to first
token (topic 1, LLM fundamentals) instead of waiting for the end. The total
time stays the same. Stream whenever someone is watching, and for long
generations: a long request that sends nothing for minutes can be dropped by
the network or by a client timeout, which is why Anthropic's docs recommend
streaming for long requests.

## Server-sent events

The big APIs stream with server-sent events (SSE): an HTTP response of
type `text/event-stream` that stays open while events arrive. Each event is
a few `field: value` lines followed by a blank line. `data:` carries the
JSON, `event:` can name the event's type, and a line starting with a colon
is a comment, which servers send to keep a quiet connection alive. A
minimal reader:

```python
import json


def sse_events(lines):
    """Yield (event name, data) for each event in an SSE body."""
    name, data = None, []
    for line in lines:
        if line == "":  # a blank line ends the event
            if data and data != ["[DONE]"]:
                yield name, json.loads("\n".join(data))
            name, data = None, []
        elif line.startswith(":"):
            continue  # a comment, often a keep-alive
        elif line.startswith("event:"):
            name = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            data.append(line.removeprefix("data:").removeprefix(" "))
```

What the events mean is up to each provider. As of December 2026:

- **OpenAI Chat Completions** sends chunks whose `choices[0].delta.content`
  holds the next piece of text, and ends with `data: [DONE]`. Usage comes
  only if you ask for it with `stream_options: {"include_usage": true}`, in
  one extra chunk just before `[DONE]`.
- **OpenAI's Responses API** sends typed events such as
  `response.output_text.delta`, and `response.completed` at the end.
- **Anthropic** sends `message_start`, then `content_block_delta` events
  with the text, then `message_delta` with the stop reason and usage, and
  finally `message_stop`, with `ping` events in between. Its usage counts
  are running totals: each new figure replaces the last, so adding them up
  overcounts.
- **Gemini** streams from a separate method, `streamGenerateContent`, whose
  events are partial responses in the usual shape.

## Reading a stream safely

- **Keep reading after the stop reason.** Usage, and sometimes the stop
  reason itself, comes in the last few events.
- **Ignore event types you don't know.** Providers add new ones, and
  Anthropic's docs ask clients to handle unknown types gracefully.
- **Expect errors in the middle.** The HTTP status was 200 when the stream
  began, so a later failure, such as an overload, arrives as an error event
  instead. Anthropic's SDK doesn't retry these, so treat one like the
  matching HTTP error and decide yourself.
- **Notice a cut-off.** If the connection ends before the final event, the
  reply is incomplete even though nothing raised an error. You may have
  missed the usage too: OpenAI warns that an interrupted stream may never
  send its usage chunk. Estimate the cost then, rather than record zero.
- **Decide what a retry shows.** A retried request writes its reply from
  the start, so clear the partial text or mark the restart. Some providers
  document how to continue a partial reply instead.
- **Moderate with care.** Checks that need the whole reply can't run on the
  first pieces, so a streamed reply may be shown before it has been
  checked.

This topic's exercise builds a reader for a simplified event format that
an adapter could produce from any of these streams.

Sources: [MDN on server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events),
[Anthropic streaming](https://platform.claude.com/docs/en/build-with-claude/streaming),
[OpenAI streaming](https://developers.openai.com/api/docs/guides/streaming-responses),
[Gemini API reference](https://aistudio.google.com/api-reference/generate-content).
