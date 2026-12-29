import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Given: the constants, types and helper the tests use. Keep them as they are.

PROTOCOL_VERSIONS = ("2026-07-28",)  # the MCP revisions this server speaks
LIST_TTL_MS = 300_000  # how long a client may cache the tools/list result, in milliseconds


class ToolError(Exception):
    """Raised by a tool for a failure the model can act on, such as a value that isn't valid."""


@dataclass(frozen=True)
class Tool:
    """A tool the server offers: what it does, the JSON Schema of its arguments, and its code."""

    description: str
    input_schema: dict[str, Any]
    function: Callable[..., Any]


@dataclass(frozen=True)
class Skill:
    """A skill: its name and description, the keywords that select it, and a loader that
    reads its body (the instructions in its SKILL.md)."""

    name: str
    description: str
    keywords: tuple[str, ...]
    load: Callable[[], str]


def words(text: str) -> set[str]:
    """The text's words: lower-cased runs of ASCII letters and digits."""
    return set(re.findall(r"[a-z0-9]+", text.lower()))


# JSON-RPC 2.0's codes, and the one MCP adds for a version the server doesn't speak.
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
UNSUPPORTED_VERSION = -32022

VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"


def _is_id(value: object) -> bool:
    """MCP ids are strings or integers; a bool is an int in Python, but not in JSON."""
    return isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


def _is_valid(message: object) -> bool:
    return (
        isinstance(message, dict)
        and message.get("jsonrpc") == "2.0"
        and isinstance(message.get("method"), str)
        and ("id" not in message or _is_id(message["id"]))
        and ("params" not in message or isinstance(message["params"], dict | list))
    )


def _error(request_id: object, code: int, message: str, data: object = None) -> dict:
    """An error response; request_id None means no id could be read, so the key is left out."""
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    response: dict[str, Any] = {"jsonrpc": "2.0"}
    if request_id is not None:
        response["id"] = request_id
    response["error"] = error
    return response


def _result(request_id: object, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": {"resultType": "complete", **result}}


def _text(text: str, is_error: bool) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle(request: Any, tools: dict[str, Tool]) -> dict | None:
    """Answer one decoded JSON-RPC message; None for a notification."""
    if not _is_valid(request):
        has_id = isinstance(request, dict) and _is_id(request.get("id"))
        return _error(request["id"] if has_id else None, INVALID_REQUEST, "Invalid Request")
    if "id" not in request:
        return None  # a notification: never answered
    request_id, method = request["id"], request["method"]
    if method not in ("tools/list", "tools/call"):
        return _error(request_id, METHOD_NOT_FOUND, "Method not found")

    params = request.get("params")
    meta = params.get("_meta") if isinstance(params, dict) else None
    if not (
        isinstance(meta, dict)
        and isinstance(meta.get(VERSION_KEY), str)
        and isinstance(meta.get(CAPABILITIES_KEY), dict)
    ):
        return _error(request_id, INVALID_PARAMS, "Invalid params")
    version = meta[VERSION_KEY]
    if version not in PROTOCOL_VERSIONS:
        data = {"supported": list(PROTOCOL_VERSIONS), "requested": version}
        return _error(request_id, UNSUPPORTED_VERSION, "Unsupported protocol version", data)

    if method == "tools/list":
        return _list_tools(request_id, tools)
    return _call_tool(request_id, params, tools)


def _list_tools(request_id: object, tools: dict[str, Tool]) -> dict:
    listed = [
        {"name": name, "description": tool.description, "inputSchema": tool.input_schema}
        for name, tool in sorted(tools.items())
    ]
    return _result(request_id, {"tools": listed, "ttlMs": LIST_TTL_MS, "cacheScope": "public"})


def _call_tool(request_id: object, params: dict, tools: dict[str, Tool]) -> dict:
    name, arguments = params.get("name"), params.get("arguments", {})
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return _error(request_id, INVALID_PARAMS, "Invalid params")
    tool = tools.get(name)
    if tool is None:
        return _error(request_id, INVALID_PARAMS, f"Unknown tool: {name}")

    # Bad arguments are the model's mistake to fix, so they are a result, not a protocol error.
    problems = _argument_problems(arguments, tool.input_schema)
    if problems:
        return _result(request_id, _text("Invalid arguments: " + "; ".join(problems), True))
    try:
        value = tool.function(**arguments)
        if isinstance(value, str):
            return _result(request_id, _text(value, False))
        text = json.dumps(value)
    except ToolError as error:
        return _result(request_id, _text(str(error), True))
    except Exception:  # noqa: BLE001 - still a tool result, but leak nothing of the bug
        return _result(request_id, _text(f"Error running {name}", True))
    return _result(request_id, {**_text(text, False), "structuredContent": value})


def _argument_problems(arguments: dict, schema: dict) -> list[str]:
    problems = [f"missing '{name}'" for name in schema.get("required", []) if name not in arguments]
    if schema.get("additionalProperties") is False:
        known = schema.get("properties", {})
        problems += [f"unexpected '{name}'" for name in arguments if name not in known]
    return problems


class SkillIndex:
    """Skills a host can offer the model, loading each body only when a request needs it."""

    def __init__(self, skills: list[Skill]) -> None:
        self._skills = list(skills)
        names = [skill.name for skill in self._skills]
        if len(set(names)) != len(names):
            raise ValueError(f"two skills share a name: {names}")
        self._bodies: dict[str, str] = {}

    def catalog(self) -> str:
        return "\n".join(f"- {skill.name}: {skill.description}" for skill in self._skills)

    def bodies_for(self, request: str) -> dict[str, str]:
        found = words(request)
        bodies = {}
        for skill in self._skills:
            if not any(keyword.lower() in found for keyword in skill.keywords):
                continue
            if skill.name not in self._bodies:
                self._bodies[skill.name] = skill.load()  # if load raises, nothing is kept
            bodies[skill.name] = self._bodies[skill.name]
        return bodies
