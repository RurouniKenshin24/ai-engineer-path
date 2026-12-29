import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Given: the two types the tests build and compare. Keep them as they are.


@dataclass(frozen=True)
class ToolCall:
    """One tool call from a model's reply.

    arguments holds the parsed arguments, or {} if they could not be read; error is then the
    reason, and None otherwise.
    """

    id: str
    name: str
    arguments: dict[str, Any]
    error: str | None = None


@dataclass(frozen=True)
class Tool:
    """A function the model may call, and the JSON Schema of its keyword arguments."""

    function: Callable[..., Any]
    schema: dict[str, Any]


_TYPE_NAMES = {
    "string": "a string",
    "integer": "an integer",
    "number": "a number",
    "boolean": "a boolean",
}


def parse_tool_calls(response: dict) -> list[ToolCall]:
    """Return a ToolCall for each {"type": "tool_call", ...} block of response["content"].

    The calls keep the blocks' order and copy each block's "id" and "name"; other blocks are
    skipped, and a response with no "content", or no tool calls, gives []. A block's
    "arguments" is either JSON text, which you parse, or an already parsed dict, used as it is.
    Text that isn't valid JSON gives arguments {} and the error "arguments are not valid JSON".
    Arguments that are not a JSON object (a list, a string, a number or null) give arguments {}
    and the error "arguments must be a JSON object". A bad block never raises, and the blocks
    after it are read as usual.
    """
    calls = []
    for block in response.get("content", []):
        if block.get("type") != "tool_call":
            continue
        arguments, error = block["arguments"], None
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments, error = {}, "arguments are not valid JSON"
        if not isinstance(arguments, dict):
            arguments, error = {}, "arguments must be a JSON object"
        calls.append(ToolCall(block["id"], block["name"], arguments, error))
    return calls


def _has_type(value: Any, type_name: str) -> bool:
    """Whether value is of the JSON Schema type type_name. A bool is never a number."""
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "string":
        return isinstance(value, str)
    if isinstance(value, bool):
        return False
    if type_name == "integer":
        return isinstance(value, int) or (isinstance(value, float) and value.is_integer())
    return isinstance(value, (int, float))  # "number"


def validate_args(args: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    """Check args against an object schema and return the problems found, or [] if none.

    schema["properties"] maps each name to {"type": ...}, perhaps with an "enum" list. The
    keys "properties", "required" and "additionalProperties" may each be missing: then there
    are no properties, nothing is required, and other arguments are allowed.

    The problems come in this order. First, each name in "required" that is missing from args,
    in the order "required" lists them: "missing required argument 'name'". Then each argument
    in the order of args, with at most one problem each:
    - not in "properties" while "additionalProperties" is False: "unexpected argument 'name'".
      When other arguments are allowed, they aren't checked at all.
    - the wrong type: "'name' must be a string" (or an integer, a number, a boolean).
    - the right type, but not in the property's "enum" (compared with ==, so 2.0 matches 2):
      "'name' must be one of [...]", with the list as repr shows it.

    Types follow JSON Schema, not Python. There is no coercion, so "5" is not an integer. A
    bool is never an integer or a number. An integer is an int, or a float with no fractional
    part such as 3.0; a number is any int or float. None matches none of the four types.
    Don't change args. The task gives the full rules.
    """
    properties = schema.get("properties", {})
    problems = [
        f"missing required argument {name!r}"
        for name in schema.get("required", [])
        if name not in args
    ]
    for name, value in args.items():
        spec = properties.get(name)
        if spec is None:
            if schema.get("additionalProperties", True) is False:
                problems.append(f"unexpected argument {name!r}")
        elif not _has_type(value, spec["type"]):
            problems.append(f"{name!r} must be {_TYPE_NAMES[spec['type']]}")
        elif "enum" in spec and value not in spec["enum"]:
            problems.append(f"{name!r} must be one of {spec['enum']!r}")
    return problems


def _result(call: ToolCall, content: str, is_error: bool) -> dict:
    return {"tool_call_id": call.id, "name": call.name, "content": content, "is_error": is_error}


def dispatch(calls: list[ToolCall], tools: dict[str, Tool]) -> list[dict]:
    """Run each call and return one result per call, in the same order ([] for no calls).

    A result is {"tool_call_id": call.id, "name": call.name, "content": str, "is_error": bool}.
    Check each call in this order; the first failure gives an error result (is_error True), and
    the function is not called:
    - the name is not in tools: "unknown tool 'name'";
    - the call has an error: that error is the content;
    - validate_args finds problems: "invalid arguments: " and the problems joined by "; ".
    Otherwise call tool.function(**call.arguments). A str result is the content as it is; any
    other result becomes json.dumps(result); is_error is False. If the function raises an
    Exception, or json.dumps does (a TypeError for a value such as a date), the content is
    "TypeName: message", as in "LookupError: no order Z-3", and is_error is True. Other
    BaseExceptions, such as KeyboardInterrupt, are not caught. One call's failure never stops
    the calls after it.
    """
    results = []
    for call in calls:
        tool = tools.get(call.name)
        if tool is None:
            results.append(_result(call, f"unknown tool {call.name!r}", True))
            continue
        if call.error is not None:
            results.append(_result(call, call.error, True))
            continue
        problems = validate_args(call.arguments, tool.schema)
        if problems:
            results.append(_result(call, "invalid arguments: " + "; ".join(problems), True))
            continue
        try:
            output = tool.function(**call.arguments)
            content = output if isinstance(output, str) else json.dumps(output)
        except Exception as error:  # noqa: BLE001 - any failure goes back to the model
            results.append(_result(call, f"{type(error).__name__}: {error}", True))
        else:
            results.append(_result(call, content, False))
    return results
