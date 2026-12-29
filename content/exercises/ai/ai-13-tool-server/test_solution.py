import copy
import json

import pytest
from solution import (
    LIST_TTL_MS,
    PROTOCOL_VERSIONS,
    Skill,
    SkillIndex,
    Tool,
    ToolError,
    handle,
    words,
)

# No host, no model and no network: each request is a dict written out below, as json.loads
# would give it for one line of the stdio stream, and the tools and skill loaders are small
# fakes that count how often they run.

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "test-host", "version": "1.0"},
}

WEATHER_SCHEMA = {
    "type": "object",
    "properties": {
        "city": {"type": "string", "description": "A city name, such as Lisbon"},
        "units": {"type": "string", "enum": ["metric", "imperial"]},
    },
    "required": ["city"],
    "additionalProperties": False,
}


class Recorder:
    """A fake tool function: records the keyword arguments of each call, then returns or raises."""

    def __init__(self, result: object = "ok", error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    def __call__(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def request(method: str, params: object = None, request_id: object = 1) -> dict:
    """A JSON-RPC request; params get the _meta every request carries, unless they are None."""
    message: dict = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = {**params, "_meta": META} if isinstance(params, dict) else params
    return message


def call(name: object, arguments: object = None, request_id: object = 1) -> dict:
    params: dict = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return request("tools/call", params, request_id)


def error_of(response: dict | None, request_id: object = 1) -> dict:
    assert isinstance(response, dict), f"expected an error response, got {response!r}"
    assert response.get("jsonrpc") == "2.0", "every response has 'jsonrpc': '2.0'"
    assert "result" not in response, f"an error response has no 'result': {response}"
    assert "error" in response, f"expected an 'error' member: {response}"
    assert response.get("id") == request_id, f"the response must echo the id {request_id!r}"
    return response["error"]


def result_of(response: dict | None, request_id: object = 1) -> dict:
    assert isinstance(response, dict), f"expected a result response, got {response!r}"
    assert response.get("jsonrpc") == "2.0", "every response has 'jsonrpc': '2.0'"
    assert "error" not in response, f"expected a result, got the error {response.get('error')}"
    assert response.get("id") == request_id, f"the response must echo the id {request_id!r}"
    result = response["result"]
    assert result.get("resultType") == "complete", "every result has 'resultType': 'complete'"
    return result


def text_result(text: str, is_error: bool) -> dict:
    return {
        "resultType": "complete",
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def weather_tools(function: Recorder | None = None) -> dict:
    return {
        "get_weather": Tool("Current weather for a city.", WEATHER_SCHEMA, function or Recorder())
    }


def test_given_constants_are_as_in_the_starter():
    assert PROTOCOL_VERSIONS == ("2026-07-28",), "keep the starter's PROTOCOL_VERSIONS"
    assert LIST_TTL_MS == 300_000, "keep the starter's LIST_TTL_MS"
    assert issubclass(ToolError, Exception)


# tools/list


def test_tools_list_returns_definitions_sorted_by_name():
    search = Tool("Search notes by words.", {"type": "object"}, Recorder())
    read = Tool(
        "Read one note by its id.",
        {"type": "object", "properties": {"note_id": {"type": "string"}}, "required": ["note_id"]},
        Recorder(),
    )
    tools = {"search_notes": search, "read_note": read, "add_tag": search}
    response = handle(request("tools/list", {}), tools)
    assert result_of(response) == {
        "resultType": "complete",
        "tools": [
            {
                "name": "add_tag",
                "description": search.description,
                "inputSchema": search.input_schema,
            },
            {
                "name": "read_note",
                "description": read.description,
                "inputSchema": read.input_schema,
            },
            {
                "name": "search_notes",
                "description": search.description,
                "inputSchema": search.input_schema,
            },
        ],
        "ttlMs": 300_000,
        "cacheScope": "public",
    }, "tools sorted by name, each with name, description and inputSchema, then the cache hints"


def test_tools_list_order_does_not_depend_on_the_dicts_order():
    a = Tool("A.", {"type": "object"}, Recorder())
    first = handle(request("tools/list", {}), {"b": a, "a": a, "c": a})
    second = handle(request("tools/list", {}), {"c": a, "a": a, "b": a})
    names = [tool["name"] for tool in result_of(first)["tools"]]
    assert names == ["a", "b", "c"]
    assert first == second, "the same tools must give the same list, whatever order the dict has"


def test_tools_list_with_no_tools_is_an_empty_list():
    assert result_of(handle(request("tools/list", {}), {})) == {
        "resultType": "complete",
        "tools": [],
        "ttlMs": LIST_TTL_MS,
        "cacheScope": "public",
    }


@pytest.mark.parametrize("request_id", [7, "req-7", 0, ""], ids=["int", "str", "zero", "empty"])
def test_responses_echo_the_request_id(request_id):
    response = handle(request("tools/list", {}, request_id), weather_tools())
    result_of(response, request_id)
    for message in (
        request("prompts/list", {}, request_id),
        {"jsonrpc": "2.0", "id": request_id, "method": "tools/list"},
        call("nope", {}, request_id),
        {"jsonrpc": "1.0", "id": request_id, "method": "tools/list"},
    ):
        assert "code" in error_of(handle(message, weather_tools()), request_id), (
            "error responses echo the id too, even a falsy one such as 0 or ''"
        )


# tools/call


def test_call_returns_a_text_result():
    weather = Recorder("Lisbon: 18 C, sunny")
    response = handle(call("get_weather", {"city": "Lisbon"}), weather_tools(weather))
    assert result_of(response) == text_result("Lisbon: 18 C, sunny", False), (
        "a str result is one text block, with isError False and no structuredContent"
    )
    assert weather.calls == [{"city": "Lisbon"}], "call the function with the arguments as keywords"


def test_call_returns_structured_content_with_its_json_text():
    value = {"city": "Lisbon", "temp_c": 18.5, "tags": ["sunny", None], "wind": True}
    response = handle(call("get_weather", {"city": "Lisbon"}), weather_tools(Recorder(value)))
    assert result_of(response) == {
        "resultType": "complete",
        "content": [{"type": "text", "text": json.dumps(value)}],
        "structuredContent": value,
        "isError": False,
    }, "a result that isn't a str goes in structuredContent, and json.dumps of it in a text block"


@pytest.mark.parametrize("value", [[1, 2, 3], 42, 0.5, False, None], ids=repr)
def test_any_json_value_can_be_structured_content(value):
    response = handle(call("get_weather", {"city": "Oslo"}), weather_tools(Recorder(value)))
    result = result_of(response)
    assert result["structuredContent"] == value and "structuredContent" in result
    assert result["content"] == [{"type": "text", "text": json.dumps(value)}]
    assert result["isError"] is False


def test_call_without_arguments_uses_no_arguments():
    clock = Recorder("09:30")
    tools = {
        "get_time": Tool("The time.", {"type": "object", "additionalProperties": False}, clock)
    }
    assert result_of(handle(call("get_time"), tools)) == text_result("09:30", False)
    assert clock.calls == [{}], "a call with no 'arguments' runs the tool with none"


def test_missing_required_argument_is_a_tool_error_result():
    weather = Recorder()
    response = handle(call("get_weather", {"units": "metric"}), weather_tools(weather))
    assert result_of(response) == text_result("Invalid arguments: missing 'city'", True), (
        "a missing required argument is a result with isError True, not a JSON-RPC error"
    )
    assert weather.calls == [], "the function must not run with invalid arguments"


def test_unexpected_argument_is_a_tool_error_when_extra_ones_are_not_allowed():
    weather = Recorder()
    response = handle(
        call("get_weather", {"city": "Rome", "colour": "red"}), weather_tools(weather)
    )
    assert result_of(response) == text_result("Invalid arguments: unexpected 'colour'", True)
    assert weather.calls == []


def test_argument_problems_are_listed_missing_first_then_unexpected_in_order():
    schema = {
        "type": "object",
        "properties": {"a": {}, "b": {}, "c": {}},
        "required": ["c", "a", "b"],
        "additionalProperties": False,
    }
    tools = {"t": Tool("T.", schema, Recorder())}
    response = handle(call("t", {"z": 1, "b": 2, "y": 3}), tools)
    assert result_of(response) == text_result(
        "Invalid arguments: missing 'c'; missing 'a'; unexpected 'z'; unexpected 'y'", True
    ), "missing ones in the order of 'required', then unexpected ones in the order of arguments"


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"additionalProperties": True},
        {"additionalProperties": {}},
        {"additionalProperties": {"type": "integer"}},
    ],
    ids=["absent", "true", "empty-schema", "schema"],
)
def test_extra_arguments_reach_the_function_when_the_schema_allows_them(extra):
    echo = Recorder("done")
    schema = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}
    tools = {"search": Tool("Search.", {**schema, **extra}, echo)}
    assert result_of(handle(call("search", {"q": "mcp", "limit": 5}), tools)) == text_result(
        "done", False
    )
    assert echo.calls == [{"q": "mcp", "limit": 5}], (
        "only 'additionalProperties': False rejects other arguments; {} and True allow them"
    )


def test_schema_without_required_or_properties_accepts_anything():
    echo = Recorder("fine")
    tools = {"anything": Tool("Anything.", {"type": "object"}, echo)}
    assert result_of(handle(call("anything", {"x": 1}), tools)) == text_result("fine", False)
    assert echo.calls == [{"x": 1}]


def test_tool_error_becomes_a_result_the_model_can_read():
    weather = Recorder(error=ToolError("No city called 'Lisbonn'. Did you mean 'Lisbon'?"))
    response = handle(call("get_weather", {"city": "Lisbonn"}), weather_tools(weather))
    assert result_of(response) == text_result(
        "No city called 'Lisbonn'. Did you mean 'Lisbon'?", True
    ), "a ToolError is a tool execution error: a result with isError True and its message"


class Broken(ToolError):
    """A subclass of ToolError counts as a ToolError too."""


def test_tool_error_subclasses_are_tool_errors():
    response = handle(
        call("get_weather", {"city": "X"}), weather_tools(Recorder(error=Broken("no")))
    )
    assert result_of(response) == text_result("no", True)


def test_any_other_exception_is_an_error_result_that_leaks_nothing():
    secret = "KeyError at /srv/app/db.py line 12, password=hunter2"
    weather = Recorder(error=KeyError(secret))
    response = handle(call("get_weather", {"city": "Lisbon"}), weather_tools(weather))
    assert result_of(response) == text_result("Error running get_weather", True), (
        "an error from inside a tool is still a tool result with isError True, so the model "
        "sees it; its text is fixed"
    )
    assert "hunter2" not in json.dumps(response), "never send the exception's text back"


def test_a_result_json_cannot_encode_is_an_error_result():
    lookup = Recorder({"seen": {"a", "b"}})  # a set: json.dumps raises TypeError
    tools = {"lookup": Tool("Look a word up.", {"type": "object"}, lookup)}
    response = handle(call("lookup", {"word": "mcp"}), tools)
    assert result_of(response) == text_result("Error running lookup", True), (
        "name the tool that failed"
    )


def test_only_exceptions_are_caught():
    weather = Recorder(error=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        handle(call("get_weather", {"city": "Lisbon"}), weather_tools(weather))


@pytest.mark.parametrize("name", ["get_wether", "forecast", ""])
def test_unknown_tool_is_a_protocol_error(name):
    weather = Recorder()
    response = handle(call(name, {"city": "Lisbon"}), weather_tools(weather))
    assert error_of(response) == {"code": -32602, "message": f"Unknown tool: {name}"}, (
        "the MCP spec makes an unknown tool a JSON-RPC error with code -32602, naming the tool"
    )
    assert weather.calls == []


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"name": 5},
        {"name": None},
        {"name": ["get_weather"]},
        {"name": "get_weather", "arguments": ["Lisbon"]},
        {"name": "get_weather", "arguments": "city=Lisbon"},
        {"name": "get_weather", "arguments": None},
    ],
    ids=["no-name", "int-name", "null-name", "list-name", "list-args", "str-args", "null-args"],
)
def test_malformed_tools_call_is_invalid_params(params):
    weather = Recorder()
    response = handle(request("tools/call", params), weather_tools(weather))
    assert error_of(response) == {"code": -32602, "message": "Invalid params"}
    assert weather.calls == []


def test_name_and_arguments_are_checked_before_the_tool_is_looked_up():
    response = handle(request("tools/call", {"name": "nope", "arguments": [1]}), weather_tools())
    assert error_of(response) == {"code": -32602, "message": "Invalid params"}


def test_handle_does_not_change_the_request():
    message = call("get_weather", {"city": "Lisbon", "colour": "red"})
    before = copy.deepcopy(message)
    handle(message, weather_tools())
    handle(request("tools/list", {}), weather_tools())
    assert message == before, "don't change the request"


# Request metadata and version


@pytest.mark.parametrize(
    "params",
    [
        None,
        [],
        ["get_weather"],
        {"name": "get_weather", "arguments": {"city": "Lisbon"}},
        {"name": "get_weather", "_meta": None},
        {"name": "get_weather", "_meta": "2026-07-28"},
        {"name": "get_weather", "_meta": {}},
        {"name": "get_weather", "_meta": {"io.modelcontextprotocol/clientCapabilities": {}}},
        {
            "name": "get_weather",
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": 20260728,
                "io.modelcontextprotocol/clientCapabilities": {},
            },
        },
        {"name": "get_weather", "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}},
        {
            "name": "get_weather",
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": None,
            },
        },
    ],
    ids=[
        "no-params",
        "empty-list",
        "list",
        "no-meta",
        "null-meta",
        "str-meta",
        "empty-meta",
        "no-version",
        "int-version",
        "no-capabilities",
        "null-capabilities",
    ],
)
def test_requests_without_the_required_meta_are_invalid_params(params):
    weather = Recorder()
    message = {"jsonrpc": "2.0", "id": 3, "method": "tools/call"}
    if params is not None:
        message["params"] = params
    response = handle(message, weather_tools(weather))
    assert error_of(response, 3) == {"code": -32602, "message": "Invalid params"}, (
        "every request needs params holding _meta with a str protocolVersion and a dict of "
        "clientCapabilities"
    )
    assert weather.calls == []


def test_client_info_is_optional():
    meta = {key: value for key, value in META.items() if not key.endswith("/clientInfo")}
    weather = Recorder("sunny")
    listed = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": meta}}
    assert [tool["name"] for tool in result_of(handle(listed, weather_tools()))["tools"]] == [
        "get_weather"
    ], "only the version and the capabilities are required in _meta; clientInfo is optional"
    called = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "get_weather", "arguments": {"city": "Oslo"}, "_meta": meta},
    }
    assert result_of(handle(called, weather_tools(weather))) == text_result("sunny", False)


def test_tools_list_needs_the_meta_too():
    response = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}, weather_tools())
    assert error_of(response, 4) == {"code": -32602, "message": "Invalid params"}


@pytest.mark.parametrize("version", ["2025-11-25", "2099-01-01", ""])
def test_unsupported_version_lists_the_supported_ones(version):
    weather = Recorder()
    meta = {**META, "io.modelcontextprotocol/protocolVersion": version}
    message = {
        "jsonrpc": "2.0",
        "id": "v1",
        "method": "tools/call",
        "params": {"name": "get_weather", "arguments": {"city": "Lisbon"}, "_meta": meta},
    }
    response = handle(message, weather_tools(weather))
    assert error_of(response, "v1") == {
        "code": -32022,
        "message": "Unsupported protocol version",
        "data": {"supported": ["2026-07-28"], "requested": version},
    }, "an unsupported version is error -32022, with the supported versions as a list"
    assert weather.calls == []


def test_version_is_checked_before_the_tool_is_looked_up():
    meta = {**META, "io.modelcontextprotocol/protocolVersion": "2025-06-18"}
    message = {
        "jsonrpc": "2.0",
        "id": 9,
        "method": "tools/call",
        "params": {"name": "no_such_tool", "_meta": meta},
    }
    assert error_of(handle(message, weather_tools()), 9)["code"] == -32022


# Methods


@pytest.mark.parametrize(
    "method", ["prompts/list", "resources/read", "tools/delete", "", "Tools/List"]
)
def test_unknown_method_is_method_not_found(method):
    response = handle(request(method, {}), weather_tools())
    assert error_of(response) == {"code": -32601, "message": "Method not found"}


def test_method_is_checked_before_the_params():
    response = handle({"jsonrpc": "2.0", "id": 2, "method": "prompts/list"}, weather_tools())
    assert error_of(response, 2) == {"code": -32601, "message": "Method not found"}, (
        "an unknown method is -32601 even when the params are missing too"
    )


# Notifications


@pytest.mark.parametrize(
    "message",
    [
        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}},
        {"jsonrpc": "2.0", "method": "notifications/progress"},
        {"jsonrpc": "2.0", "method": "no/such/method", "params": []},
        {"jsonrpc": "2.0", "method": "tools/list"},
    ],
    ids=["cancelled", "no-params", "unknown-method", "tools-list"],
)
def test_notifications_get_no_response(message):
    assert handle(message, weather_tools()) is None, "a message without an 'id' gets no response"


def test_a_notification_never_runs_a_tool():
    weather = Recorder()
    message = {
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {"name": "get_weather", "arguments": {"city": "Lisbon"}, "_meta": META},
    }
    assert handle(message, weather_tools(weather)) is None
    assert weather.calls == [], "do nothing for a notification"


# Invalid requests


@pytest.mark.parametrize(
    "message",
    [
        None,
        "tools/list",
        42,
        [],
        [{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}],
        {},
        {"jsonrpc": "2.0"},
        {"jsonrpc": "2.0", "method": 1, "params": "bar"},
        {"jsonrpc": "2.0", "method": None},
        {"method": "tools/list"},
        {"jsonrpc": "1.0", "method": "tools/list"},
        {"jsonrpc": 2.0, "method": "tools/list"},
        {"jsonrpc": "2.0", "method": "tools/list", "params": "x"},
        {"jsonrpc": "2.0", "method": "tools/list", "params": None},
        {"jsonrpc": "2.0", "method": "tools/list", "params": 3},
    ],
    ids=[
        "null",
        "str",
        "int",
        "empty-batch",
        "batch",
        "empty-object",
        "no-method",
        "int-method",
        "null-method",
        "no-jsonrpc",
        "jsonrpc-1.0",
        "jsonrpc-float",
        "str-params",
        "null-params",
        "int-params",
    ],
)
def test_invalid_messages_without_a_usable_id_get_an_error_with_no_id(message):
    response = handle(message, weather_tools())
    assert isinstance(response, dict), "an invalid message gets an error response, even with no id"
    assert response.get("jsonrpc") == "2.0"
    assert response.get("error") == {"code": -32600, "message": "Invalid Request"}
    assert "id" not in response, "when no valid id can be read, leave 'id' out (MCP's schema)"
    assert "result" not in response


@pytest.mark.parametrize("bad_id", [None, True, False, 1.5, ["a"], {"n": 1}], ids=repr)
def test_an_invalid_id_makes_the_request_invalid(bad_id):
    message = {"jsonrpc": "2.0", "id": bad_id, "method": "tools/list", "params": {"_meta": META}}
    response = handle(message, weather_tools())
    assert response is not None, "an 'id' that is present but invalid is not a notification"
    assert response.get("error") == {"code": -32600, "message": "Invalid Request"}
    assert "id" not in response, "an invalid id can't be echoed: leave 'id' out"


@pytest.mark.parametrize(
    "message",
    [
        {"jsonrpc": "1.0", "id": 5, "method": "tools/list"},
        {"id": 5, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 5},
        {"jsonrpc": "2.0", "id": 5, "result": {}},
        {"jsonrpc": "2.0", "id": 5, "method": ["tools/list"]},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/list", "params": "x"},
    ],
    ids=["jsonrpc-1.0", "no-jsonrpc", "no-method", "a-response", "list-method", "str-params"],
)
def test_invalid_requests_with_a_valid_id_echo_it(message):
    assert error_of(handle(message, weather_tools()), 5) == {
        "code": -32600,
        "message": "Invalid Request",
    }


def test_error_responses_have_data_only_for_the_version_error():
    for message in (
        request("prompts/list", {}),
        call("nope", {}),
        request("tools/call", {"name": 5}),
        {"jsonrpc": "2.0", "method": 5},
    ):
        assert "data" not in handle(message, weather_tools())["error"], message


# Skills


class Loader:
    """A fake skill loader: counts its calls, then returns the body or raises."""

    def __init__(self, body: str, error: Exception | None = None) -> None:
        self.body = body
        self.error = error
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.body


def make_skills() -> tuple[list[Skill], dict[str, Loader]]:
    loaders = {
        "pdf-forms": Loader("# PDF forms\nUse scripts/fill.py to fill a form."),
        "release-notes": Loader("# Release notes\nGroup changes by type."),
        "invoices": Loader("# Invoices\nCheck the VAT number first."),
    }
    skills = [
        Skill("pdf-forms", "Fill in PDF forms.", ("pdf", "form"), loaders["pdf-forms"]),
        Skill(
            "release-notes",
            "Write release notes from merged changes.",
            ("release", "changelog"),
            loaders["release-notes"],
        ),
        Skill(
            "invoices", "Check and file supplier invoices.", ("Invoice", "VAT"), loaders["invoices"]
        ),
    ]
    return skills, loaders


def test_words_is_as_given():
    assert words("Fill the PDF-form, now! v2_final") == {
        "fill",
        "the",
        "pdf",
        "form",
        "now",
        "v2",
        "final",
    }
    assert words("") == set()


def test_catalog_lists_names_and_descriptions_in_order():
    skills, loaders = make_skills()
    index = SkillIndex(skills)
    assert index.catalog() == (
        "- pdf-forms: Fill in PDF forms.\n"
        "- release-notes: Write release notes from merged changes.\n"
        "- invoices: Check and file supplier invoices."
    ), "one '- name: description' line per skill, in the given order, joined by newlines"
    assert all(loader.calls == 0 for loader in loaders.values()), (
        "building the index and its catalog must not load any skill's body"
    )


def test_empty_index():
    index = SkillIndex([])
    assert index.catalog() == ""
    assert index.bodies_for("fill the pdf form") == {}


def test_duplicate_names_are_rejected():
    skills, _ = make_skills()
    with pytest.raises(ValueError):
        SkillIndex([*skills, Skill("invoices", "Another.", ("bill",), Loader("x"))])


def test_bodies_for_loads_only_the_matching_skills():
    skills, loaders = make_skills()
    index = SkillIndex(skills)
    assert index.bodies_for("Please fill in this PDF for me") == {
        "pdf-forms": "# PDF forms\nUse scripts/fill.py to fill a form."
    }
    assert loaders["pdf-forms"].calls == 1
    assert loaders["release-notes"].calls == 0 and loaders["invoices"].calls == 0, (
        "a skill that doesn't match must never be loaded"
    )


def test_bodies_for_matches_whole_words_ignoring_case():
    skills, loaders = make_skills()
    index = SkillIndex(skills)
    assert list(index.bodies_for("Is the vat on this INVOICE right?")) == ["invoices"], (
        "keywords and requests are compared in lower case"
    )
    assert index.bodies_for("I sent three invoices and some forms") == {}, (
        "only whole words match: 'invoices' is not 'invoice', and 'forms' is not 'form'"
    )
    assert loaders["pdf-forms"].calls == 0


def test_bodies_for_keeps_the_catalog_order():
    skills, _ = make_skills()
    index = SkillIndex(skills)
    found = index.bodies_for("The changelog says the invoice PDF was fixed in this release")
    assert list(found) == ["pdf-forms", "release-notes", "invoices"], (
        "matching skills come in the catalog's order, not the request's"
    )


def test_bodies_are_loaded_once_and_reused():
    skills, loaders = make_skills()
    index = SkillIndex(skills)
    first = index.bodies_for("draft the release notes")
    second = index.bodies_for("one more release, please")
    assert first == second == {"release-notes": "# Release notes\nGroup changes by type."}
    assert loaders["release-notes"].calls == 1, "load each body at most once, then reuse it"


def test_a_failed_load_is_not_cached():
    flaky = Loader("# Invoices\nCheck the VAT number first.", error=OSError("disk busy"))
    index = SkillIndex([Skill("invoices", "Invoices.", ("invoice",), flaky)])
    with pytest.raises(OSError):
        index.bodies_for("check this invoice")
    flaky.error = None
    assert index.bodies_for("check this invoice") == {
        "invoices": "# Invoices\nCheck the VAT number first."
    }, "if load raises, let the error through and try again at the next match"
    assert flaky.calls == 2


def test_no_match_returns_an_empty_dict():
    skills, loaders = make_skills()
    assert SkillIndex(skills).bodies_for("What's the weather in Lisbon?") == {}
    assert sum(loader.calls for loader in loaders.values()) == 0
