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


def handle(request: Any, tools: dict[str, Tool]) -> dict | None:
    """Answer one decoded JSON-RPC message for an MCP server that offers tools/list and
    tools/call. Return the response as a dict, or None for a notification.

    A response is {"jsonrpc": "2.0", "id": ..., "result": {...}} or
    {"jsonrpc": "2.0", "id": ..., "error": {"code": int, "message": str}}. Check in this order,
    and answer at the first rule that applies:

    1. Not a valid request: not a dict; "jsonrpc" not exactly "2.0"; "method" missing or not a
       str; "id" present but not a str or an int (True, None and 1.5 are not ids); "params"
       present but not a dict or a list. Error -32600 "Invalid Request", with the message's
       "id" if it is a valid id, and with no "id" key at all otherwise.
    2. No "id" key: a notification. Return None and do nothing else.
    3. "method" not "tools/list" or "tools/call": error -32601 "Method not found".
    4. "params" missing or not a dict, or params["_meta"] not a dict holding
       "io.modelcontextprotocol/protocolVersion" (a str) and
       "io.modelcontextprotocol/clientCapabilities" (a dict): error -32602 "Invalid params".
       "io.modelcontextprotocol/clientInfo" is optional: don't require it.
    5. The version not in PROTOCOL_VERSIONS: error -32022 "Unsupported protocol version", with
       "data": {"supported": list(PROTOCOL_VERSIONS), "requested": the version}.

    tools/list: the result is {"resultType": "complete", "tools": [...],
    "ttlMs": LIST_TTL_MS, "cacheScope": "public"}, with {"name", "description", "inputSchema"}
    for each tool, sorted by name.

    tools/call, in this order:
    - params["name"] not a str, or params["arguments"] present but not a dict: error -32602
      "Invalid params". No "arguments" means {}.
    - A name not in tools: error -32602 "Unknown tool: <name>".
    - Argument problems: each name in the schema's "required" that is missing, in the order
      "required" lists them, as "missing 'city'"; then, only if the schema's
      "additionalProperties" is False (not just falsy, like {}), each argument not in its
      "properties", in the arguments' order, as "unexpected 'colour'". If there are any, the
      result is a text result with isError True: "Invalid arguments: " and the problems
      joined by "; ".
    - Otherwise call tool.function(**arguments). A str is a text result, isError False. Any
      other value is a text result holding json.dumps(value), isError False, plus
      "structuredContent": value. A ToolError gives a text result of str(error), isError True.
      Any other Exception, from the tool or from json.dumps, gives a text result of
      "Error running <name>", isError True, with nothing from the exception in it.

    A text result is {"resultType": "complete", "content": [{"type": "text", "text": ...}],
    "isError": ...}. Only error -32022 has "data". Don't change request.
    """
    raise NotImplementedError


class SkillIndex:
    """Skills a host can offer the model, loading each body only when a request needs it."""

    def __init__(self, skills: list[Skill]) -> None:
        """Keep the skills in their given order. Raise ValueError if two share a name. Don't
        load any body here."""
        raise NotImplementedError

    def catalog(self) -> str:
        """One "- name: description" line per skill, in order, joined by newlines; "" if
        there are none. No body is loaded."""
        raise NotImplementedError

    def bodies_for(self, request: str) -> dict[str, str]:
        """Map each matching skill's name to its body, in catalog order ({} if none match).

        A skill matches when one of its keywords, lower-cased, is in words(request). Load a
        body only when its skill matches, and at most once: keep it and reuse it on later
        matches. If load raises, let the error through and keep nothing, so the next match
        tries again.
        """
        raise NotImplementedError
