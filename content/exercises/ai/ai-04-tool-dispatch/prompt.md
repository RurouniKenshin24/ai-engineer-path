# Tool dispatch

Your team's support assistant can look orders up. Each request to the model lists the tools it
may use, and when a question needs one, the reply holds tool calls instead of an answer: an ID,
a tool name and the arguments. The model runs nothing itself. Your code reads the calls, checks
the arguments, runs the functions and sends back one result per call, tagged with the call's
ID, so that the model can carry on. Models get calls wrong now and then: a number sent as a
string, a value that isn't on the allowed list, JSON cut off at the output limit, a tool that
doesn't exist. None of that may crash the app or reach your functions unchecked. Each problem
goes back to the model as an error result that says what was wrong, so that it can fix the call
or tell the user.

Every provider shapes tool calls a little differently, so an adapter turns each provider's reply
into the simple format below, and turns your results into the provider's format.

## Task

The starter gives you two dataclasses; use them as they are. `ToolCall(id, name, arguments,
error=None)` is one call: `arguments` is a dict, and `error` is `None` or the reason the
arguments could not be read. `Tool(function, schema)` is a function the model may call and the
JSON Schema of its keyword arguments.

Write `parse_tool_calls(response)`. `response` is a dict whose `"content"` is a list of blocks.
Return a `ToolCall` for each block whose `"type"` is `"tool_call"`, in order, and skip the other
blocks. A response with no `"content"`, or no tool calls, gives `[]`. A block's `"arguments"`
is either JSON text, as OpenAI's APIs send it, or a dict that is already parsed, as Anthropic's
and Gemini's APIs send it.

- Text that is not valid JSON gives `arguments` `{}` and the error
  `"arguments are not valid JSON"`.
- Arguments that are not a JSON object (a dict), such as a list, a string, a number or `null`,
  give `arguments` `{}` and the error `"arguments must be a JSON object"`.

Write `validate_args(args, schema)`. It checks a dict of arguments against an object schema and
returns a list of problems, or `[]` if there are none. Its `"properties"` map argument names to
schemas with a `"type"`: `"string"`, `"integer"`, `"number"` or `"boolean"`, and perhaps an
`"enum"`, a list of the allowed values. `"properties"`, `"required"` and
`"additionalProperties"` may each be left out: then there are no properties, nothing is
required, and other arguments are allowed. The problems come in this order:

1. Each name in `"required"` that is missing from `args`, in the order `"required"` lists them:
   `"missing required argument 'status'"`.
2. Then each argument in the order of `args`, with at most one problem each:
   - not in `"properties"`, when `"additionalProperties"` is `False`:
     `"unexpected argument 'colour'"`. When other arguments are allowed, don't check them.
   - the wrong type: `"'limit' must be an integer"`, or `a string`, `a number`, `a boolean`.
   - the right type, but not in the property's `"enum"`:
     `"'status' must be one of ['open', 'shipped', 'delivered']"`, the list as `repr` shows it.

Follow JSON Schema's types, not Python's. There is no coercion, so `"5"` is not an integer. A
`bool` is a boolean and never an integer or a number, although Python makes `True` an `int`. An
integer is an `int`, or a `float` with no fractional part such as `3.0`; a number is any `int`
or `float`. `None` matches none of the four types. Don't change `args`.

Write `dispatch(calls, tools)`. `tools` maps names to `Tool`s. Return one result per call, in the
order of `calls`: `{"tool_call_id": call.id, "name": call.name, "content": ..., "is_error":
...}`, where `content` is always a string. For each call, check in this order, and at the first
failure return an error result (`is_error` `True`) without calling the function:

1. The tool is not in `tools`: `"unknown tool 'cancel_order'"`.
2. The call has an `error`: that message as the content.
3. `validate_args` finds problems: `"invalid arguments: "` followed by the problems joined with
   `"; "`.

Otherwise call `tool.function(**call.arguments)`. A `str` result is the content as it is; any
other result is turned into JSON text with `json.dumps`, and `is_error` is `False`. If the
function raises an exception, or `json.dumps` does (it raises `TypeError` for a value such as a
`date`), the content is the exception's type name and message, as in
`"LookupError: no order Z-3"`, with `is_error` `True`. Catch only exceptions derived from
`Exception`, so that `KeyboardInterrupt` and `SystemExit` still stop the program. One call's
failure never stops the calls after it. Passing the raw message on keeps the exercise simple; in
production, map exceptions to messages that leave out internals such as paths and keys.

## Examples

```python
orders = {"A-1001": {"status": "shipped", "eta_days": 2}}

def get_order(order_id):
    if order_id not in orders:
        raise LookupError(f"no order {order_id}")
    return orders[order_id]

def search_orders(status, limit=10):
    return f"{min(limit, 3)} {status} orders"

search_schema = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["open", "shipped", "delivered"]},
        "limit": {"type": "integer"},
    },
    "required": ["status"],
    "additionalProperties": False,
}
tools = {
    "get_order": Tool(get_order, {
        "type": "object",
        "properties": {"order_id": {"type": "string"}},
        "required": ["order_id"],
        "additionalProperties": False,
    }),
    "search_orders": Tool(search_orders, search_schema),
}

response = {
    "stop_reason": "tool_use",
    "content": [
        {"type": "text", "text": "Let me check."},
        {"type": "tool_call", "id": "call_1", "name": "get_order",
         "arguments": '{"order_id": "A-1001"}'},
        {"type": "tool_call", "id": "call_2", "name": "search_orders",
         "arguments": {"status": "lost", "limit": "5"}},
        {"type": "tool_call", "id": "call_3", "name": "get_order",
         "arguments": '{"order_id": "Z-3"}'},
        {"type": "tool_call", "id": "call_4", "name": "get_order",
         "arguments": '{"order_id": "A-10'},
    ],
}
calls = parse_tool_calls(response)
# [ToolCall("call_1", "get_order", {"order_id": "A-1001"}),
#  ToolCall("call_2", "search_orders", {"status": "lost", "limit": "5"}),
#  ToolCall("call_3", "get_order", {"order_id": "Z-3"}),
#  ToolCall("call_4", "get_order", {}, "arguments are not valid JSON")]

dispatch(calls, tools)
# [{"tool_call_id": "call_1", "name": "get_order",
#   "content": '{"status": "shipped", "eta_days": 2}', "is_error": False},
#  {"tool_call_id": "call_2", "name": "search_orders",
#   "content": "invalid arguments: 'status' must be one of ['open', 'shipped', "
#              "'delivered']; 'limit' must be an integer",
#   "is_error": True},
#  {"tool_call_id": "call_3", "name": "get_order",
#   "content": "LookupError: no order Z-3", "is_error": True},
#  {"tool_call_id": "call_4", "name": "get_order",
#   "content": "arguments are not valid JSON", "is_error": True}]
```

```python
validate_args({"status": "open", "limit": 3.0}, search_schema)  # []
validate_args({"limit": True, "colour": "red"}, search_schema)
# ["missing required argument 'status'",
#  "'limit' must be an integer",
#  "unexpected argument 'colour'"]
```

## Constraints

- A response holds at most 100 blocks. Each `"tool_call"` block has a string `"id"` and
  `"name"`, and `"arguments"` that is a string or a dict.
- Each property's schema has a `"type"` from the four above, and its `"enum"`, if any, lists
  values of that type. Every name in `"required"` is in `"properties"`. Nested objects and
  arrays are not used.
- `calls` holds at most 100 calls.
