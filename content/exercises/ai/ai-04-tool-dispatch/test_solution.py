import copy
import json
from datetime import date

import pytest
from solution import Tool, ToolCall, dispatch, parse_tool_calls, validate_args

# No model and no network: the replies are written out below, and the tools are small fakes
# that record how they were called.

ORDER_SCHEMA = {
    "type": "object",
    "properties": {"order_id": {"type": "string", "description": "Such as A-1001"}},
    "required": ["order_id"],
    "additionalProperties": False,
}

SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["open", "shipped", "delivered"]},
        "limit": {"type": "integer", "description": "The most orders to return"},
        "min_total": {"type": "number"},
        "gift": {"type": "boolean"},
    },
    "required": ["status"],
    "additionalProperties": False,
}

STATUS_ENUM = "'status' must be one of ['open', 'shipped', 'delivered']"


class Recorder:
    """A fake tool function: records the keyword arguments of each call, then returns or raises."""

    def __init__(self, result: object = None, error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    def __call__(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def tool_block(call_id: str, name: str, arguments: object) -> dict:
    return {"type": "tool_call", "id": call_id, "name": name, "arguments": arguments}


def test_parse_reads_tool_calls_in_order_and_skips_other_blocks():
    response = {
        "stop_reason": "tool_use",
        "content": [
            {"type": "text", "text": "Let me look those up."},
            tool_block("call_1", "get_order", '{"order_id": "A-1001"}'),
            {"type": "reasoning", "text": "The user asked about two things."},
            tool_block("call_2", "search_orders", {"status": "open", "limit": 2}),
            tool_block("call_3", "last_delivery", "{}"),
            tool_block("call_4", "get_order", ' {"order_id": "B-7", "note": {"tags": [1, 2]}} '),
        ],
    }
    assert parse_tool_calls(response) == [
        ToolCall("call_1", "get_order", {"order_id": "A-1001"}),
        ToolCall("call_2", "search_orders", {"status": "open", "limit": 2}),
        ToolCall("call_3", "last_delivery", {}),
        ToolCall("call_4", "get_order", {"order_id": "B-7", "note": {"tags": [1, 2]}}),
    ], "one ToolCall per tool_call block, in order: JSON text is parsed and a dict is used as it is"

    answer = {"stop_reason": "end", "content": [{"type": "text", "text": "It ships today."}]}
    assert parse_tool_calls(answer) == [], "a reply with no tool calls gives []"
    assert parse_tool_calls({"stop_reason": "end", "content": []}) == []
    assert parse_tool_calls({"stop_reason": "end"}) == [], "a reply with no content gives []"


@pytest.mark.parametrize(
    "raw, error",
    [
        ('{"order_id": "A-10', "arguments are not valid JSON"),
        ("{'order_id': 'A-1001'}", "arguments are not valid JSON"),
        ("order_id=A-1001", "arguments are not valid JSON"),
        ("", "arguments are not valid JSON"),
        ('["A-1001"]', "arguments must be a JSON object"),
        ('"A-1001"', "arguments must be a JSON object"),
        ("1001", "arguments must be a JSON object"),
        ("null", "arguments must be a JSON object"),
    ],
    ids=["cut-off", "python-quotes", "not-json", "empty", "list", "string", "number", "null"],
)
def test_parse_reports_arguments_that_are_not_a_json_object(raw, error):
    response = {
        "content": [
            tool_block("call_9", "get_order", raw),
            tool_block("call_10", "get_order", '{"order_id": "A-1001"}'),
        ]
    }
    calls = parse_tool_calls(response)
    assert calls[0] == ToolCall("call_9", "get_order", {}, error), (
        "arguments that can't be read give arguments {} and the error message, not an exception"
    )
    assert calls[1] == ToolCall("call_10", "get_order", {"order_id": "A-1001"}), (
        "one bad call doesn't spoil the others"
    )


@pytest.mark.parametrize(
    "args",
    [
        {"status": "open"},
        {"status": "shipped", "limit": 10, "min_total": 25.5, "gift": False},
        {"limit": 3.0, "status": "delivered"},
        {"status": "open", "min_total": 20, "limit": -2},
        {"status": "open", "min_total": 0, "gift": True},
    ],
    ids=["required-only", "all", "integer-as-3.0", "int-as-number", "zero-and-true"],
)
def test_validate_accepts_arguments_that_match(args):
    before = copy.deepcopy(args)
    assert validate_args(args, SEARCH_SCHEMA) == [], (
        "as in JSON Schema, 3.0 counts as an integer and any int or float as a number"
    )
    assert args == before, "don't change the arguments"


def test_validate_checks_required_and_extra_arguments_only_when_the_schema_says_so():
    open_schema = {"type": "object", "properties": {"q": {"type": "string"}}}
    assert validate_args({}, open_schema) == [], "nothing is required unless listed in required"
    assert validate_args({"q": "parcel", "page": 2}, open_schema) == [], (
        "JSON Schema allows other arguments unless additionalProperties is false"
    )
    assert validate_args({"q": 5, "page": "two"}, open_schema) == ["'q' must be a string"]
    assert validate_args({}, {"type": "object"}) == []
    closed = {"type": "object", "additionalProperties": False}
    assert validate_args({"x": 1}, closed) == ["unexpected argument 'x'"]
    allowed = {"type": "object", "additionalProperties": True}
    assert validate_args({"x": 1}, allowed) == [], (
        "additionalProperties true allows other arguments, as leaving it out does"
    )


@pytest.mark.parametrize(
    "name, value, message",
    [
        ("status", 5, "'status' must be a string"),
        ("status", None, "'status' must be a string"),
        ("status", ["open"], "'status' must be a string"),
        ("limit", "5", "'limit' must be an integer"),
        ("limit", 2.5, "'limit' must be an integer"),
        ("limit", True, "'limit' must be an integer"),
        ("limit", None, "'limit' must be an integer"),
        ("min_total", "12.50", "'min_total' must be a number"),
        ("min_total", False, "'min_total' must be a number"),
        ("gift", 1, "'gift' must be a boolean"),
        ("gift", "true", "'gift' must be a boolean"),
        ("gift", None, "'gift' must be a boolean"),
    ],
    ids=repr,
)
def test_validate_reports_a_wrong_type(name, value, message):
    args = {"status": "open"}
    args[name] = value
    assert validate_args(args, SEARCH_SCHEMA) == [message], (
        "no coercion: a string is never a number, and a bool is never an integer or a number"
    )


def test_validate_reports_missing_unexpected_and_enum_problems_in_order():
    assert validate_args({}, SEARCH_SCHEMA) == ["missing required argument 'status'"]
    assert validate_args({"status": "lost"}, SEARCH_SCHEMA) == [STATUS_ENUM]
    assert validate_args({"status": "Open"}, SEARCH_SCHEMA) == [STATUS_ENUM], "case matters"
    assert validate_args({"status": 3}, SEARCH_SCHEMA) == ["'status' must be a string"], (
        "a value of the wrong type gets only the type problem, not the enum one too"
    )

    pair = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "integer", "enum": [1, 2, 3]}},
        "required": ["b", "a"],
        "additionalProperties": False,
    }
    assert validate_args({}, pair) == [
        "missing required argument 'b'",
        "missing required argument 'a'",
    ], "missing arguments in the order required lists them"
    assert validate_args({"a": "x", "b": 4}, pair) == ["'b' must be one of [1, 2, 3]"]
    assert validate_args({"a": "x", "b": 2.0}, pair) == [], "2.0 equals 2"

    args = {"gift": "yes", "colour": "red", "limit": 1.5, "status": "lost", "id": 7}
    assert validate_args(args, SEARCH_SCHEMA) == [
        "'gift' must be a boolean",
        "unexpected argument 'colour'",
        "'limit' must be an integer",
        STATUS_ENUM,
        "unexpected argument 'id'",
    ], "problems with the given arguments come in the order of args, not of properties"
    assert validate_args({"limit": 2, "extra": True}, SEARCH_SCHEMA) == [
        "missing required argument 'status'",
        "unexpected argument 'extra'",
    ], "missing arguments come first"


def test_dispatch_runs_each_call_and_returns_results_in_order():
    order = {"id": "A-1001", "status": "shipped", "items": 2, "gift": False}
    get_order = Recorder(result=order)
    search = Recorder(result="No open orders.")
    tools = {
        "get_order": Tool(get_order, ORDER_SCHEMA),
        "search_orders": Tool(search, SEARCH_SCHEMA),
    }
    calls = [
        ToolCall("call_1", "search_orders", {"status": "open", "limit": 5}),
        ToolCall("call_2", "get_order", {"order_id": "A-1001"}),
        ToolCall("call_3", "get_order", {"order_id": "B-7"}),
    ]
    results = dispatch(calls, tools)
    assert [r["tool_call_id"] for r in results] == ["call_1", "call_2", "call_3"], (
        "one result per call, in the order of the calls, each with its call's id"
    )
    assert results[0] == {
        "tool_call_id": "call_1",
        "name": "search_orders",
        "content": "No open orders.",
        "is_error": False,
    }, "a string result is sent as it is"
    assert set(results[1]) == {"tool_call_id", "name", "content", "is_error"}
    assert results[1]["name"] == "get_order"
    assert results[1]["is_error"] is False
    assert isinstance(results[1]["content"], str), "content is always a string"
    assert json.loads(results[1]["content"]) == order, "any other result is sent as JSON text"
    assert search.calls == [{"status": "open", "limit": 5}], "call with the arguments as keywords"
    assert get_order.calls == [{"order_id": "A-1001"}, {"order_id": "B-7"}]

    for value in ([1, 2], 3.5, None, True):
        tools = {"get_order": Tool(Recorder(result=value), ORDER_SCHEMA)}
        (result,) = dispatch([ToolCall("call_4", "get_order", {"order_id": "A-1"})], tools)
        assert result["is_error"] is False
        assert json.loads(result["content"]) == value

    assert dispatch([], tools) == []


def test_dispatch_turns_each_failure_into_an_error_result():
    get_order = Recorder(error=LookupError("no order A-9"))
    search = Recorder(result="2 open orders")
    last = Recorder(result=date(2026, 12, 24))
    tools = {
        "get_order": Tool(get_order, ORDER_SCHEMA),
        "search_orders": Tool(search, SEARCH_SCHEMA),
        "last_delivery": Tool(last, {"type": "object", "additionalProperties": False}),
    }
    calls = [
        ToolCall("c1", "get_order", {"order_id": "A-9"}),
        ToolCall("c2", "cancel_order", {"order_id": "A-1001"}),
        ToolCall("c3", "search_orders", {}, "arguments are not valid JSON"),
        ToolCall("c4", "search_orders", {"status": "lost", "limit": "5"}),
        ToolCall("c5", "last_delivery", {}),
        ToolCall("c6", "search_orders", {"status": "open"}),
        ToolCall("c7", "refund", {}, "arguments must be a JSON object"),
    ]
    results = dispatch(calls, tools)
    assert len(results) == 7, "one result per call, even when calls fail"
    expected = [
        ("c1", "get_order", "LookupError: no order A-9", True),
        ("c2", "cancel_order", "unknown tool 'cancel_order'", True),
        ("c3", "search_orders", "arguments are not valid JSON", True),
        (
            "c4",
            "search_orders",
            f"invalid arguments: {STATUS_ENUM}; 'limit' must be an integer",
            True,
        ),
    ]
    for result, (call_id, name, content, is_error) in zip(results, expected, strict=False):
        assert result == {
            "tool_call_id": call_id,
            "name": name,
            "content": content,
            "is_error": is_error,
        }
    assert results[4]["is_error"] is True, "a result that json.dumps can't turn into JSON fails"
    assert results[4]["content"].startswith("TypeError: "), results[4]["content"]
    assert results[5] == {
        "tool_call_id": "c6",
        "name": "search_orders",
        "content": "2 open orders",
        "is_error": False,
    }, "a failed call doesn't stop the calls after it"
    assert results[6]["content"] == "unknown tool 'refund'", "check the tool name first"

    assert search.calls == [{"status": "open"}], (
        "never run a tool whose arguments failed to parse or validate"
    )
    assert get_order.calls == [{"order_id": "A-9"}]


def test_dispatch_lets_interrupts_through():
    tools = {"get_order": Tool(Recorder(error=KeyboardInterrupt()), ORDER_SCHEMA)}
    with pytest.raises(KeyboardInterrupt):
        dispatch([ToolCall("c1", "get_order", {"order_id": "A-1"})], tools)


def test_parse_then_dispatch_answers_a_reply_with_parallel_calls():
    orders = {"A-1001": {"status": "shipped", "eta_days": 2}}

    def get_order(order_id: str) -> dict:
        if order_id not in orders:
            raise LookupError(f"no order {order_id}")
        return orders[order_id]

    def search_orders(status: str, limit: int = 10) -> str:
        return f"{min(limit, 3)} {status} orders"

    tools = {
        "get_order": Tool(get_order, ORDER_SCHEMA),
        "search_orders": Tool(search_orders, SEARCH_SCHEMA),
    }
    response = {
        "stop_reason": "tool_use",
        "content": [
            {"type": "text", "text": "I'll check both."},
            tool_block("toolu_1", "get_order", {"order_id": "A-1001"}),
            tool_block("toolu_2", "get_order", '{"order_id": "Z-3"}'),
            tool_block("toolu_3", "search_orders", '{"status": "open", "limit": 2}'),
            tool_block("toolu_4", "search_orders", '{"status": "open", "limit": 2'),
        ],
    }
    results = dispatch(parse_tool_calls(response), tools)
    assert [(r["tool_call_id"], r["is_error"]) for r in results] == [
        ("toolu_1", False),
        ("toolu_2", True),
        ("toolu_3", False),
        ("toolu_4", True),
    ]
    assert json.loads(results[0]["content"]) == {"status": "shipped", "eta_days": 2}
    assert results[1]["content"] == "LookupError: no order Z-3"
    assert results[2]["content"] == "2 open orders"
    assert results[3]["content"] == "arguments are not valid JSON"
