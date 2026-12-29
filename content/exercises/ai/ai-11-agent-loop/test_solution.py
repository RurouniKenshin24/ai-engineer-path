import copy

import pytest
from solution import AgentResult, Reply, ToolCall, run_agent

# No model and no network. The "model" is a scripted fake: it returns its replies in turn,
# records a copy of every request, and checks each request the way a provider's API would,
# so a conversation with a missing or misplaced tool result fails loudly.

TASK = "How long does the Kestrel 2 battery last?"
USER = {"role": "user", "content": TASK}

PAGES = {
    "kestrel": "Kestrel 2 shipped in March 2026 with a 40-hour battery.",
    "osprey": "Osprey, the Kestrel's predecessor, was discontinued in 2024.",
}


def check_request(messages: list[dict]) -> None:
    """Fail the way an API would on a malformed conversation."""
    assert messages, "the model was called with no messages"
    assert messages[0] == USER, 'the conversation must start with {"role": "user", "content": task}'
    i = 1
    while i < len(messages):
        message = messages[i]
        assert message.get("role") == "assistant", (
            f"message {i} should be the model's turn, but is {message!r}: every tool result must "
            "directly follow the assistant message whose call it answers"
        )
        assert "tool_calls" in message, (
            f"message {i}, the model's turn, needs \"tool_calls\": the reply's tuple, () if empty"
        )
        calls = message["tool_calls"]
        results = messages[i + 1 : i + 1 + len(calls)]
        expected = [(call.id, call.name) for call in calls]
        found = [(r.get("tool_call_id"), r.get("name")) for r in results if r.get("role") == "tool"]
        assert found == expected, (
            f"the {len(calls)} call(s) in message {i} need one tool result each, right after it, "
            f"in the same order: expected (id, name) pairs {expected}, found {found}"
        )
        i += 1 + len(calls)
    assert messages[-1]["role"] != "assistant", (
        "the model was called again right after its own reply: run its tool calls first, or "
        "stop, since a reply with no tool calls is the final answer"
    )


class ScriptedModel:
    """A fake model. Each scripted reply is a Reply, or a function that builds one from the
    messages, so that a reply can depend on what the tools returned."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.requests: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> Reply:
        request = copy.deepcopy(messages)
        self.requests.append(request)
        check_request(request)
        assert self.replies, (
            f"the model was called {len(self.requests)} times, more than this test scripted: "
            "the run should have stopped by now"
        )
        reply = self.replies.pop(0)
        return reply if isinstance(reply, Reply) else reply(request)


class Notebook:
    """The tools of a tiny research agent, with a log of every call that ran."""

    def __init__(self) -> None:
        self.notes: list[str] = []
        self.log: list[tuple] = []

    def search(self, query: str) -> str:
        self.log.append(("search", query))
        hits = [text for key, text in PAGES.items() if key in query.lower()]
        return "\n".join(hits) if hits else f"No results for {query!r}."

    def add_note(self, text: str) -> str:
        self.log.append(("add_note", text))
        self.notes.append(text)
        return f"Saved note {len(self.notes)}."

    def read_notes(self) -> str:
        self.log.append(("read_notes",))
        return "\n".join(f"{n}. {note}" for n, note in enumerate(self.notes, 1)) or "No notes."

    def tools(self) -> dict:
        return {"search": self.search, "add_note": self.add_note, "read_notes": self.read_notes}


def call(call_id: str, name: str, **arguments) -> ToolCall:
    return ToolCall(call_id, name, arguments)


def asks(*calls: ToolCall, text: str = "", tokens: int = 100) -> Reply:
    return Reply(text, tuple(calls), tokens)


def answers(text: str, tokens: int = 100) -> Reply:
    return Reply(text, (), tokens)


def said(reply: Reply) -> dict:
    """The assistant message a reply becomes."""
    return {"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls}


def result(call_id: str, name: str, content: str, is_error: bool = False) -> dict:
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "name": name,
        "content": content,
        "is_error": is_error,
    }


def search_forever(count: int, tokens: int = 100) -> list[Reply]:
    """Replies that never answer: each asks for one more search."""
    return [asks(call(f"c{n}", "search", query="kestrel"), tokens=tokens) for n in range(count)]


def test_returns_the_answer_when_no_tool_is_needed():
    reply = answers("Ask me about a product.", tokens=120)
    model = ScriptedModel(reply)
    got = run_agent(model, Notebook().tools(), TASK, max_steps=5, max_tokens=1000)
    assert isinstance(got, AgentResult)
    assert got.answer == "Ask me about a product."
    assert got.stopped == "answer", 'a reply with no tool calls ends the run with "answer"'
    assert got.steps == 1, "steps counts the model calls made"
    assert got.tokens == 120, "tokens adds up each reply's tokens"
    assert model.requests == [[USER]], 'the first request holds only {"role": "user", ...}'
    assert got.messages == [USER, said(reply)], (
        "messages is the whole conversation, ending with the final answer; an assistant "
        'message always has "tool_calls", the empty tuple when there are none'
    )

    got = run_agent(
        ScriptedModel(answers("")), Notebook().tools(), TASK, max_steps=5, max_tokens=99
    )
    assert (got.answer, got.stopped) == ("", "answer"), (
        'an empty final reply is still an answer, ""; None means that the run was stopped'
    )


def test_runs_a_tool_and_sends_its_result_back():
    first = asks(call("c1", "search", query="Kestrel battery"), text="Let me look.", tokens=200)
    final = answers("About 40 hours.", tokens=260)
    model = ScriptedModel(first, final)
    notebook = Notebook()
    got = run_agent(model, notebook.tools(), TASK, max_steps=5, max_tokens=1000)
    assert notebook.log == [("search", "Kestrel battery")], (
        "call the tool with the call's arguments as keyword arguments"
    )
    assert model.requests[1] == [
        USER,
        said(first),
        result("c1", "search", PAGES["kestrel"]),
    ], (
        "append the reply as it came (its text and its tool_calls tuple), then one result per "
        "call: role, tool_call_id, name, the tool's string as content, and is_error"
    )
    assert (got.answer, got.stopped, got.steps, got.tokens) == ("About 40 hours.", "answer", 2, 460)
    assert got.messages == [*model.requests[1], said(final)]


def test_runs_every_call_of_a_reply_in_order():
    reply = asks(
        call("a", "search", query="osprey"),
        call("b", "add_note", text="Osprey was discontinued."),
        call("c", "search", query="nothing here"),
    )
    model = ScriptedModel(reply, answers("Done."))
    notebook = Notebook()
    run_agent(model, notebook.tools(), TASK, max_steps=5, max_tokens=1000)
    assert notebook.log == [
        ("search", "osprey"),
        ("add_note", "Osprey was discontinued."),
        ("search", "nothing here"),
    ], "run the calls one by one, in the order the reply gives them"
    assert model.requests[1][2:] == [
        result("a", "search", PAGES["osprey"]),
        result("b", "add_note", "Saved note 1."),
        result("c", "search", "No results for 'nothing here'."),
    ], "one result per call, in the calls' order, each tagged with its call's ID and name"


def test_a_research_run_reads_what_its_tools_return():
    def note_the_last_result(messages: list[dict]) -> Reply:
        return asks(call("c2", "add_note", text=messages[-1]["content"]))

    def answer_from_notes(messages: list[dict]) -> Reply:
        return answers(f"From my notes: {messages[-1]['content']}")

    model = ScriptedModel(
        asks(call("c1", "search", query="Kestrel 2 battery life")),
        note_the_last_result,
        asks(call("c3", "read_notes")),
        answer_from_notes,
    )
    notebook = Notebook()
    got = run_agent(model, notebook.tools(), TASK, max_steps=10, max_tokens=10_000)
    assert notebook.notes == [PAGES["kestrel"]], "the model noted what search returned"
    assert got.answer == f"From my notes: 1. {PAGES['kestrel']}"
    assert (got.stopped, got.steps, got.tokens) == ("answer", 4, 400)
    assert len(got.messages) == 8, "user, then three calls with their results, then the answer"


def test_an_unknown_tool_gets_an_error_result():
    reply = asks(
        call("c1", "browse", url="https://example.com/kestrel"),
        call("c2", "search", query="kestrel"),
    )
    model = ScriptedModel(reply, answers("The battery lasts 40 hours."))
    notebook = Notebook()
    got = run_agent(model, notebook.tools(), TASK, max_steps=5, max_tokens=1000)
    assert model.requests[1][2] == result(
        "c1",
        "browse",
        "unknown tool 'browse'; available tools: add_note, read_notes, search",
        is_error=True,
    ), "an unknown tool is an error result naming the tools that exist, sorted, not a crash"
    assert model.requests[1][3] == result("c2", "search", PAGES["kestrel"])
    assert notebook.log == [("search", "kestrel")], "the calls after a bad one still run"
    assert got.stopped == "answer", "the model can recover from an error result"


def test_a_failing_tool_gets_an_error_result():
    def lookup(page: str) -> str:
        raise LookupError(f"no page {page!r}")

    tools = {**Notebook().tools(), "lookup": lookup}
    reply = asks(
        call("c1", "lookup", page="Heron"),
        call("c2", "search", q="kestrel"),
        call("c3", "search", query="kestrel"),
    )
    model = ScriptedModel(reply, answers("40 hours."))
    got = run_agent(model, tools, TASK, max_steps=5, max_tokens=1000)
    first, second, third = model.requests[1][2:]
    assert first == result("c1", "lookup", "LookupError: no page 'Heron'", is_error=True), (
        'an exception becomes an error result: "TypeName: message"'
    )
    assert second["is_error"] is True
    assert second["content"].startswith("TypeError: "), (
        "a call with the wrong argument names raises TypeError, which is an error result too"
    )
    assert third == result("c3", "search", PAGES["kestrel"]), "one failure stops no other call"
    assert got.answer == "40 hours."


def test_only_exceptions_are_turned_into_results():
    def stop(**_: object) -> str:
        raise KeyboardInterrupt

    model = ScriptedModel(asks(call("c1", "stop")))
    with pytest.raises(KeyboardInterrupt):
        run_agent(model, {"stop": stop}, TASK, max_steps=5, max_tokens=1000)


def test_errors_from_the_model_are_not_caught():
    def overloaded(messages: list[dict]) -> Reply:
        raise ConnectionError("503 overloaded")

    model = ScriptedModel(asks(call("c1", "search", query="kestrel")), overloaded)
    with pytest.raises(ConnectionError):
        run_agent(model, Notebook().tools(), TASK, max_steps=5, max_tokens=1000)


def test_stops_after_max_steps():
    model = ScriptedModel(*search_forever(3, tokens=150))
    notebook = Notebook()
    got = run_agent(model, notebook.tools(), TASK, max_steps=3, max_tokens=100_000)
    assert got.answer is None, "a run that is stopped has no answer"
    assert got.stopped == "max_steps"
    assert (got.steps, got.tokens) == (3, 450)
    assert len(model.requests) == 3, "max_steps caps the model calls"
    assert len(notebook.log) == 3, "the last reply's tool calls still run"
    assert got.messages[-1] == result("c2", "search", PAGES["kestrel"]), (
        "the conversation ends with the last results, so every call has its result"
    )

    model = ScriptedModel(*search_forever(1))
    got = run_agent(model, Notebook().tools(), TASK, max_steps=1, max_tokens=100_000)
    assert (got.answer, got.stopped, got.steps) == (None, "max_steps", 1)


def test_an_answer_on_the_last_allowed_step_counts():
    model = ScriptedModel(asks(call("c1", "search", query="kestrel")), answers("40 hours."))
    got = run_agent(model, Notebook().tools(), TASK, max_steps=2, max_tokens=1000)
    assert (got.answer, got.stopped, got.steps) == ("40 hours.", "answer", 2)


def test_stops_when_the_token_budget_is_spent():
    model = ScriptedModel(*search_forever(3, tokens=400))
    notebook = Notebook()
    got = run_agent(model, notebook.tools(), TASK, max_steps=10, max_tokens=1000)
    assert got.answer is None
    assert got.stopped == "budget"
    assert (got.steps, got.tokens) == (3, 1200), (
        "the budget is checked before each call: 800 < 1000 allows a third call, which takes "
        "the total to 1200, and only then does the run stop"
    )
    assert len(notebook.log) == 3, "the tools of the step that spent the budget still run"
    assert got.messages[-1]["role"] == "tool", (
        "the tools of the step that spent the budget still run, so every call has its result"
    )

    model = ScriptedModel(*search_forever(2, tokens=500))
    got = run_agent(model, Notebook().tools(), TASK, max_steps=10, max_tokens=1000)
    assert (got.stopped, got.steps, got.tokens) == ("budget", 2, 1000), (
        "a run that has used exactly max_tokens has nothing left for another call"
    )


def test_an_answer_that_goes_past_the_budget_is_kept():
    model = ScriptedModel(
        asks(call("c1", "search", query="kestrel"), tokens=600), answers("40 hours.", tokens=700)
    )
    got = run_agent(model, Notebook().tools(), TASK, max_steps=10, max_tokens=1000)
    assert (got.answer, got.stopped, got.steps, got.tokens) == ("40 hours.", "answer", 2, 1300), (
        "the tokens are spent either way, so a final answer is returned even past the budget"
    )


def test_max_steps_is_checked_before_the_budget():
    model = ScriptedModel(*search_forever(2, tokens=600))
    got = run_agent(model, Notebook().tools(), TASK, max_steps=2, max_tokens=1000)
    assert (got.stopped, got.steps, got.tokens) == ("max_steps", 2, 1200), (
        'when both limits are reached, the run stops with "max_steps"'
    )


@pytest.mark.parametrize(("max_steps", "max_tokens"), [(0, 1000), (-1, 1000), (5, 0), (5, -20)])
def test_rejects_limits_below_one(max_steps, max_tokens):
    model = ScriptedModel(answers("40 hours."))
    with pytest.raises(ValueError):
        run_agent(model, Notebook().tools(), TASK, max_steps=max_steps, max_tokens=max_tokens)
    assert model.requests == [], "check the limits before calling the model"
