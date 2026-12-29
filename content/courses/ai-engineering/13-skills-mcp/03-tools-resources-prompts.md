# Tools, resources and prompts

A server offers three kinds of capability, told apart by who decides when
each one is used:

- **Tools** are model-controlled: functions the model chooses to call,
  such as a ticket search. The specification still wants a person able
  to deny any call (page 5).
- **Resources** are application-driven: data named by a URI, such as a
  file, a database schema or a wiki page, that the host decides to put in
  context. Clients list them with `resources/list` and fetch them with
  `resources/read`; templates describe families of URIs.
- **Prompts** are user-controlled: templates with arguments that the user
  picks, often as a slash command, fetched with `prompts/get`.

A server lists which of the three it offers in its capabilities, which
`server/discover` returns (page 2). Hosts differ in how they show
resources and prompts, so check yours.

## Listing and calling tools

`tools/list` returns each tool's `name`, `description` and `inputSchema`,
a JSON Schema for its arguments: the same three parts as a tool definition
in topic 4, Structured output and tool use, so a host can pass them on to
whichever model API it uses. A tool may add an `outputSchema` and
annotations such as `readOnlyHint` and `destructiveHint`: hints that a
client must not trust from an untrusted server. Since 2026-07-28 a list
result also carries caching hints (`ttlMs`, `cacheScope`), and servers
should list tools in a stable order, which helps a model's prompt cache
(topic 1, LLM fundamentals). Names are unique only within a server, so a
host with two servers' `search` tools must tell them apart, for example
by prefixing a name it gives each server; servers' own names can clash.

`tools/call` takes a name and arguments. Its result holds a list of
content blocks (text, images, audio, or resources, linked or embedded),
an optional `structuredContent` value matching the output schema, and
`isError`. For backward compatibility, a tool that returns structured
content should also put its JSON text in a text block.

## Two kinds of failure

The specification sorts failures by who can fix them:

- **Protocol errors** are JSON-RPC errors for problems with the request
  itself: an unknown tool or a malformed request (-32602), or a failure
  in the server outside any tool (-32603). A model is unlikely to recover
  from these, though the host may still hand it one, as topic 4's loop
  did.
- **Tool execution errors** are ordinary results with `isError: true`, for
  any error from the tool: a date in the wrong format, a value out of
  range, a failed API call, even a crash (a server can first retry a
  passing outage, as topic 4 advised). Clients should show them to the
  model so that it can correct itself. Revisions before 2025-11-25 also
  listed invalid arguments among protocol errors.

```python
fixable = {  # the host shows this to the model, which can retry
    "resultType": "complete",
    "content": [{"type": "text",
                 "text": "No city 'Lisbonn'. Did you mean Lisbon?"}],
    "isError": True,
}
protocol_error = {  # a JSON-RPC error, with no result at all
    "jsonrpc": "2.0",
    "id": 12,
    "error": {"code": -32602, "message": "Unknown tool: get_wether"},
}
```

Write error text as topic 4 taught, and leak no internals. This topic's
exercise returns both shapes.

## When the server needs the user

With elicitation, a server asks the user for input partway through a
request, either as a form, which must never ask for passwords, keys or
payment details, or by sending the user to a URL for anything sensitive.
Since 2026-07-28 a server no longer sends requests of its own: it returns
a result marked `input_required`, and the client retries the original
request with the answers. The same revision deprecated two older client
features: sampling, where a server asks the host's model for a completion,
and roots, where the client tells a server which folders matter, as a hint
rather than a permission.

Sources: [MCP tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools),
[MCP resources](https://modelcontextprotocol.io/specification/2026-07-28/server/resources),
[MCP prompts](https://modelcontextprotocol.io/specification/2026-07-28/server/prompts),
[Caching](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching),
[Elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation),
[Deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated).
