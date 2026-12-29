# Tool server

Your team's AI assistants, in several MCP hosts, should look things up in its weather data, so
you write one Model Context Protocol (MCP) server. Every message is JSON-RPC 2.0, and the core of
a server is the function that answers one message. It decides what the model sees when something
goes wrong: a misspelled city should get a result the model can fix, a broken message a protocol
error, and a bug in your code should leak nothing.

You write that handler for `tools/list` and `tools/call`, following the current MCP revision,
2026-07-28, and a small index of skills that loads each one only when a request needs it.

## Task

The starter gives you `PROTOCOL_VERSIONS`, `LIST_TTL_MS`, `ToolError`, the dataclasses
`Tool(description, input_schema, function)` and `Skill(name, description, keywords, load)`, and
the helper `words(text)`. Use them as they are.

Write `handle(request, tools)`. `request` is one decoded message, whatever `json.loads` gave
for one line, and `tools` maps tool names to `Tool`s. Return the response as a dict, or `None`
for a notification. A response is `{"jsonrpc": "2.0", "id": ..., "result": {...}}` or
`{"jsonrpc": "2.0", "id": ..., "error": {"code": ..., "message": ...}}`. Check in this order,
and answer at the first rule that applies:

1. **Not a valid request:** not a dict, `"jsonrpc"` not exactly `"2.0"`, `"method"` missing or
   not a string, `"id"` present but not a string or an integer (`True`, `None` and `1.5` are
   not ids in MCP), or `"params"` present but not an object or an array. Return error
   `-32600` `"Invalid Request"`. Echo the message's `"id"` if it has a valid one; otherwise
   leave the `"id"` key out. (Plain JSON-RPC 2.0 sends `"id": null` here; MCP's schema leaves
   the member out. MCP has no batches, so a list is invalid too.)
2. **A notification,** a valid message with no `"id"` key, whatever its method. Return `None`
   and do nothing else.
3. **An unknown method,** anything but `"tools/list"` and `"tools/call"`: error `-32601`
   `"Method not found"`. (A real server must also answer `server/discover`; this one leaves it
   out.)
4. **Missing request metadata.** In this revision there is no handshake: every request carries
   its protocol version and the client's capabilities in `params["_meta"]`. If `"params"` is
   missing or not a dict, or `params["_meta"]` is not a dict holding
   `"io.modelcontextprotocol/protocolVersion"` (a string) and
   `"io.modelcontextprotocol/clientCapabilities"` (a dict), return error `-32602`
   `"Invalid params"`. The optional `"io.modelcontextprotocol/clientInfo"` isn't required.
5. **A version this server doesn't speak,** one not in `PROTOCOL_VERSIONS`: error `-32022`
   `"Unsupported protocol version"`, with `"data": {"supported": [...], "requested": ...}`,
   the supported versions as a list and the version the request asked for.

For `tools/list`, the result is:

```python
{"resultType": "complete",
 "tools": [{"name": ..., "description": ..., "inputSchema": ...}, ...],
 "ttlMs": LIST_TTL_MS, "cacheScope": "public"}
```

with one entry per tool, sorted by name, so that the list is stable for clients and prompt
caches.

For `tools/call`, check in this order:

- `params["name"]` is not a string, or `params["arguments"]` is present but not a dict: error
  `-32602` `"Invalid params"`. No `"arguments"` means `{}`.
- The name is not in `tools`: error `-32602` `"Unknown tool: get_wether"`, with the name.
- **Argument problems:** each name in the schema's `"required"` that is missing from the
  arguments, in the order `"required"` lists them, as `"missing 'city'"`; then, only if the
  schema's `"additionalProperties"` is `False` (not just falsy, like `{}`), each argument not in
  its `"properties"`, in the arguments' order, as `"unexpected 'colour'"`. If there are any,
  return a text result with `isError` `True`: `"Invalid arguments: "` followed by the problems
  joined with `"; "`. Types and ranges are the tool's own job.
- Otherwise call `tool.function(**arguments)`. A `str` is a text result with `isError`
  `False`. Any other value is a text result holding `json.dumps(value)`, with `isError` `False`
  and `"structuredContent": value` beside it. A `ToolError` gives a text result holding
  `str(error)`, with `isError` `True`. Any other exception, from the tool or from
  `json.dumps` (a set, say), gives a text result holding `"Error running get_weather"`, with
  the tool's name, and `isError` `True`: nothing from the exception. Catch only `Exception`
  and its subclasses.

A text result is `{"resultType": "complete", "content": [{"type": "text", "text": ...}],
"isError": ...}`. Only error `-32022` has a `"data"` member, and `handle` doesn't change
`request`. This is the specification's split since its 2025-11-25 revision: problems with the
request itself are protocol errors, and anything from the tool, bad arguments included, is a
result the host shows the model.

Write the class `SkillIndex`:

- `SkillIndex(skills)` keeps the skills in their order and raises `ValueError` if two share a
  name. It loads no body.
- `catalog()` returns one `"- name: description"` line per skill, in order, joined with
  `"\n"`, or `""` for no skills. This is what a host puts in the model's instructions.
- `bodies_for(request)` returns a dict from the name of each matching skill to its body, in
  catalog order, or `{}`. A skill matches when one of its keywords, lower-cased, is in
  `words(request)`. Call a skill's `load()` only when it matches, and at most once: keep the
  body and reuse it on later matches. If `load()` raises, let the error through and keep
  nothing, so that the next match tries again.

The keyword rule stands in for the model's own choice from the catalog, so that the tests are
deterministic.

## Examples

```python
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}

def get_weather(city, units="metric"):
    if city != "Lisbon":
        raise ToolError(f"No data for {city!r} yet. Cities with data: Lisbon.")
    return {"city": city, "temp": 18}

schema = {"type": "object",
          "properties": {"city": {"type": "string"}, "units": {"type": "string"}},
          "required": ["city"], "additionalProperties": False}
tools = {"get_weather": Tool("Current weather for a city.", schema, get_weather)}

handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list",
        "params": {"_meta": META}}, tools)
# {"jsonrpc": "2.0", "id": 1, "result": {"resultType": "complete",
#   "tools": [{"name": "get_weather", "description": "Current weather for a city.",
#              "inputSchema": schema}],
#   "ttlMs": 300000, "cacheScope": "public"}}

handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "get_weather", "arguments": {"city": "Lisbon"},
                   "_meta": META}}, tools)
# {"jsonrpc": "2.0", "id": 2, "result": {"resultType": "complete",
#   "content": [{"type": "text", "text": '{"city": "Lisbon", "temp": 18}'}],
#   "structuredContent": {"city": "Lisbon", "temp": 18}, "isError": False}}

handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "get_weather", "arguments": {"town": "Porto"},
                   "_meta": META}}, tools)
# result: {"resultType": "complete", "isError": True, "content": [{"type": "text",
#   "text": "Invalid arguments: missing 'city'; unexpected 'town'"}]}

handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "get_wether", "_meta": META}}, tools)
# {"jsonrpc": "2.0", "id": 4,
#  "error": {"code": -32602, "message": "Unknown tool: get_wether"}}

handle({"jsonrpc": "2.0", "id": 5, "method": "tools/list"}, tools)
# {"jsonrpc": "2.0", "id": 5, "error": {"code": -32602, "message": "Invalid params"}}

handle({"jsonrpc": "2.0", "method": "notifications/cancelled",
        "params": {"requestId": 2}}, tools)  # None

handle({"jsonrpc": "2.0", "method": 1, "params": "bar"}, tools)
# {"jsonrpc": "2.0", "error": {"code": -32600, "message": "Invalid Request"}}
```

```python
index = SkillIndex([
    Skill("pdf-forms", "Fill in PDF forms.", ("pdf", "form"), load_pdf_forms),
    Skill("invoices", "Check supplier invoices.", ("invoice", "vat"), load_invoices),
])
index.catalog()
# "- pdf-forms: Fill in PDF forms.\n- invoices: Check supplier invoices."
index.bodies_for("Is the VAT on this invoice right?")
# {"invoices": "..."}: load_invoices ran once, load_pdf_forms never
index.bodies_for("Fill in my forms")  # {}: "forms" is not the keyword "form"
```

## Constraints

- A schema's `"required"`, if present, lists strings, and its `"properties"` is a dict.
  Argument names are Python identifiers, and each tool accepts every argument its schema allows.
- A tool returns a `str` or a JSON value, except where a test returns one `json.dumps` can't
  encode.
- No id is a float such as `2.0`.
- Keywords are single words of ASCII letters and digits.
