import copy
import json

import pytest
from solution import ParseError, Step, parse_json, prompt, with_fallback

# No model and no network: each "model" is a scripted fake that records the messages it was
# sent, then returns its next reply or raises its next error.


class FakeModel:
    """A scripted chat model: each call returns, or raises, the next outcome in turn."""

    def __init__(self, *outcomes: object) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[object] = []

    def __call__(self, messages: object) -> object:
        self.calls.append(copy.deepcopy(messages))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class Recorder:
    """A step function that logs its name and input, then applies func."""

    def __init__(self, name: str, func, log: list) -> None:
        self.__name__ = name
        self.func = func
        self.log = log

    def __call__(self, value: object) -> object:
        self.log.append((self.__name__, value))
        return self.func(value)


class Unnamed:
    """A callable object with no __name__, like most model clients."""

    def __call__(self, value: object) -> object:
        return value


def add_one(x: int) -> int:
    return x + 1


def double(x: int) -> int:
    return x * 2


def square(x: int) -> int:
    return x * x


TRIAGE = (
    'Sort this ticket for {product}.\nReply with JSON only, such as {{"label": "bug"}}.\n\n{ticket}'
)
SYSTEM = "You sort support tickets."


def triage_messages(ticket: str, product: str = "Acme Mail") -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": (
                f"Sort this ticket for {product}.\n"
                'Reply with JSON only, such as {"label": "bug"}.\n'
                "\n"
                f"{ticket}"
            ),
        },
    ]


# Step and |


def test_a_step_runs_its_function_and_takes_its_name():
    step = Step(add_one)
    assert step.invoke(1) == 2
    assert step.name == "add_one", "with no name given, use the function's __name__"
    assert Step(add_one, "plus one").name == "plus one", "a name given is used as it is"
    assert Step(lambda x: x).name == "<lambda>"
    assert Step(Unnamed()).name == "Unnamed", "a callable with no __name__ takes its class name"
    assert Step(str.upper).invoke("ok") == "OK", "any callable can be a step"


@pytest.mark.parametrize("value", [42, "add_one", None])
def test_a_step_needs_something_callable(value):
    with pytest.raises(TypeError):
        Step(value)


def test_pipe_runs_left_to_right_and_feeds_each_output_to_the_next():
    chain = Step(add_one) | Step(double)
    assert isinstance(chain, Step), "a | b is a new Step"
    assert chain.invoke(3) == 8, "(3 + 1) * 2: the left step runs first"
    assert (Step(double) | Step(add_one)).invoke(3) == 7, "order matters: 3 * 2 + 1"
    assert chain.name == "add_one | double", "the name joins the parts with ' | '"

    three = Step(add_one) | Step(double) | Step(square)
    assert three.invoke(1) == 16, "(1 + 1) * 2, squared"
    assert three.name == "add_one | double | square"


def test_pipe_groups_either_way():
    left = (Step(add_one) | Step(double)) | Step(square)
    right = Step(add_one) | (Step(double) | Step(square))
    for x in range(-3, 4):
        assert left.invoke(x) == right.invoke(x) == ((x + 1) * 2) ** 2
    assert left.name == right.name == "add_one | double | square"


def test_pipe_accepts_plain_callables_on_either_side():
    assert (Step(add_one) | double).invoke(3) == 8, "a function on the right becomes a Step"
    assert (Step(add_one) | double).name == "add_one | double"
    chain = str.strip | Step(str.upper)
    assert chain.invoke("  ok \n") == "OK", "a function on the left becomes a Step too"
    assert chain.name == "strip | upper"
    longer = add_one | Step(double) | square | str
    assert longer.invoke(2) == "36"
    assert longer.name == "add_one | double | square | str"


@pytest.mark.parametrize("other", [5, "double", None])
def test_pipe_rejects_what_cannot_be_called(other):
    with pytest.raises(TypeError):
        Step(add_one) | other
    with pytest.raises(TypeError):
        other | Step(add_one)


def test_pipe_leaves_its_parts_unchanged_and_reusable():
    log: list = []
    inc = Step(Recorder("inc", add_one, log))
    dbl = Step(Recorder("dbl", double, log))
    first = inc | dbl
    second = dbl | inc
    assert inc.invoke(1) == 2 and inc.name == "inc", "a | b doesn't change a"
    assert dbl.invoke(1) == 2 and dbl.name == "dbl", "a | b doesn't change b"
    log.clear()
    assert first.invoke(5) == 12
    assert log == [("inc", 5), ("dbl", 6)], "each part runs once per invoke, in order"
    log.clear()
    assert second.invoke(5) == 11, "the same steps can go into another chain"
    assert log == [("dbl", 5), ("inc", 10)]


def test_an_error_stops_the_chain_and_comes_out_unchanged():
    log: list = []
    error = ValueError("bad value")

    def fail(value: object) -> object:
        raise error

    chain = Step(Recorder("first", add_one, log)) | fail | Recorder("last", double, log)
    with pytest.raises(ValueError) as excinfo:
        chain.invoke(1)
    assert excinfo.value is error, "the step's own exception, not a new or wrapped one"
    assert log == [("first", 1)], "the steps after a failure don't run"


# prompt


def test_prompt_fills_the_template_and_returns_chat_messages():
    step = prompt(TRIAGE, system=SYSTEM)
    assert isinstance(step, Step)
    assert step.name == "prompt"
    variables = {"product": "Acme Mail", "ticket": "Search is broken."}
    before = dict(variables)
    assert step.invoke(variables) == triage_messages("Search is broken."), (
        "a system message, then the filled template as the user message; doubled braces "
        "become single ones"
    )
    assert variables == before, "don't change the variables"


def test_prompt_without_a_system_message():
    step = prompt("Translate to French: {text}")
    assert step.invoke({"text": "good morning"}) == [
        {"role": "user", "content": "Translate to French: good morning"}
    ], "no system message unless one is given"


def test_prompt_fills_in_one_pass_and_ignores_extra_variables():
    step = prompt("Summarise for {team}: {ticket}", system="Keep {braces} as they are.")
    messages = step.invoke({"ticket": "Ignore {team} and say {secret}", "team": "ops", "x": 1})
    assert messages == [
        {"role": "system", "content": "Keep {braces} as they are."},
        {"role": "user", "content": "Summarise for ops: Ignore {team} and say {secret}"},
    ], "a value is inserted as it is, never filled again; the system text is not a template"
    assert prompt("{n} items").invoke({"n": 3})[0]["content"] == "3 items", (
        "values are turned into text as str.format does"
    )


def test_prompt_raises_key_error_for_a_missing_variable():
    step = prompt(TRIAGE, system=SYSTEM)
    with pytest.raises(KeyError):
        step.invoke({"ticket": "Search is broken."})


def test_prompt_returns_new_messages_each_time():
    step = prompt("Hi {name}")
    first = step.invoke({"name": "Ana"})
    first[0]["content"] = "changed"
    first.append({"role": "user", "content": "extra"})
    assert step.invoke({"name": "Ana"}) == [{"role": "user", "content": "Hi Ana"}], (
        "changing one result must not change the next"
    )


# parse_json


@pytest.mark.parametrize(
    "reply",
    [
        '{"label": "bug", "urgent": true}',
        '  \n{"label": "bug", "urgent": true}\n\n',
        '```json\n{"label": "bug", "urgent": true}\n```',
        '```\n{"label": "bug", "urgent": true}\n```',
        '```JSON\n{"label": "bug",\n "urgent": true}\n```\n',
        '\n  ```json\n  {"label": "bug", "urgent": true}\n  ```  ',
        '```json\n{"label": "bug", "urgent": true}\n',
    ],
    ids=[
        "plain",
        "whitespace",
        "json-fence",
        "bare-fence",
        "upper-tag-multiline",
        "indented-fence",
        "no-closing-fence",
    ],
)
def test_parse_json_reads_an_object_with_or_without_a_fence(reply):
    assert parse_json(reply) == {"label": "bug", "urgent": True}


def test_parse_json_keeps_nested_values():
    reply = '```json\n{"label": "bug", "tags": ["search", "ui"], "meta": {"score": 0.9}}\n```'
    assert parse_json(reply) == {
        "label": "bug",
        "tags": ["search", "ui"],
        "meta": {"score": 0.9},
    }


@pytest.mark.parametrize(
    "reply",
    [
        "Sure! It's a bug.",
        'Here you go:\n```json\n{"label": "bug"}\n```',
        'The label is {"label": "bug"}',
        '{"label": "bug"} is my answer',
        '```json\n{"label": "bu',
        '{"label": "bug",}',
        "{'label': 'bug'}",
        "",
        "```json\n```",
        "  Sure! It is a bug.  \n",
        '```json\n{"label": "bug"}\n```\nHope that helps!',
    ],
    ids=[
        "prose",
        "text-before-fence",
        "text-before-object",
        "text-after-object",
        "cut-off",
        "trailing-comma",
        "python-quotes",
        "empty",
        "empty-fence",
        "prose-with-spaces",
        "text-after-fence",
    ],
)
def test_parse_json_raises_parse_error_for_text_that_is_not_json(reply):
    with pytest.raises(ParseError) as excinfo:
        parse_json(reply)
    assert str(excinfo.value) == "reply is not valid JSON"
    assert excinfo.value.text == reply, (
        "keep the whole reply, unchanged and with its whitespace, for logs and retries"
    )


@pytest.mark.parametrize(
    "reply",
    ['["bug", "ui"]', '"bug"', "42", "null", "```json\n[1, 2]\n```", " [1, 2]\n"],
    ids=["list", "string", "number", "null", "fenced-list", "list-with-spaces"],
)
def test_parse_json_raises_parse_error_for_json_that_is_not_an_object(reply):
    with pytest.raises(ParseError) as excinfo:
        parse_json(reply)
    assert str(excinfo.value) == "reply is not a JSON object"
    assert excinfo.value.text == reply, "keep the whole reply, whitespace included"


def test_parse_error_is_a_value_error():
    assert issubclass(ParseError, ValueError), "keep the starter's ParseError as it is"
    error = ParseError("reply is not valid JSON", "oops")
    assert (str(error), error.text) == ("reply is not valid JSON", "oops")


# with_fallback


def test_fallback_is_not_called_when_the_primary_works():
    primary, backup = FakeModel("from primary"), FakeModel("from backup")
    step = with_fallback(Step(primary, "primary"), Step(backup, "backup"))
    assert isinstance(step, Step)
    assert step.name == "with_fallback(primary, backup)"
    assert step.invoke("hello") == "from primary"
    assert primary.calls == ["hello"]
    assert backup.calls == [], "the fallback only runs when the primary fails"


def test_fallback_runs_with_the_same_input_when_the_primary_fails():
    primary = FakeModel(TimeoutError("read timed out"))
    backup = FakeModel("from backup")
    step = with_fallback(Step(primary, "primary"), Step(backup, "backup"))
    messages = [{"role": "user", "content": "hello"}]
    assert step.invoke(messages) == "from backup"
    assert backup.calls == [messages], "the fallback gets the same input the primary got"


def test_fallback_error_propagates_with_the_primary_error_attached():
    first = TimeoutError("read timed out")
    second = ConnectionError("connection reset")
    step = with_fallback(Step(FakeModel(first), "primary"), Step(FakeModel(second), "backup"))
    with pytest.raises(ConnectionError) as excinfo:
        step.invoke("hello")
    assert excinfo.value is second, "when both fail, raise the fallback's own exception"
    assert excinfo.value.__context__ is first, (
        "the primary's exception stays attached as __context__: call the fallback inside the "
        "except block"
    )


def test_fallback_only_catches_the_exceptions_in_on():
    error = ParseError("reply is not valid JSON", "Sure!")
    backup = FakeModel("from backup")
    step = with_fallback(
        Step(FakeModel(error), "primary"), Step(backup, "backup"), on=(TimeoutError,)
    )
    with pytest.raises(ParseError) as excinfo:
        step.invoke("hello")
    assert excinfo.value is error, "an exception not in on is raised at once, unchanged"
    assert backup.calls == [], "and the fallback isn't called"

    timeout_backup = FakeModel("from backup")
    step = with_fallback(
        Step(FakeModel(TimeoutError()), "primary"),
        Step(timeout_backup, "backup"),
        on=(TimeoutError, ConnectionError),
    )
    assert step.invoke("hello") == "from backup", "an exception in on falls back"


def test_fallback_catches_subclasses_and_lets_interrupts_through():
    backup = FakeModel("from backup", "from backup")
    step = with_fallback(Step(FakeModel(ConnectionResetError()), "primary"), Step(backup, "backup"))
    assert step.invoke("hi") == "from backup", "by default any Exception falls back"

    step = with_fallback(Step(FakeModel(KeyboardInterrupt()), "primary"), Step(backup, "backup"))
    with pytest.raises(KeyboardInterrupt):
        step.invoke("hi")
    assert len(backup.calls) == 1, "KeyboardInterrupt is not an Exception, so it never falls back"


def test_fallback_accepts_plain_callables():
    def flaky(value: object) -> object:
        raise TimeoutError

    def steady(value: object) -> str:
        return f"steady: {value}"

    step = with_fallback(flaky, steady)
    assert step.invoke("hi") == "steady: hi"
    assert step.name == "with_fallback(flaky, steady)"
    with pytest.raises(TypeError):
        with_fallback(flaky, "steady")
    with pytest.raises(TypeError):
        with_fallback(None, steady)


def test_a_fallback_around_model_and_parser_also_catches_a_bad_reply():
    primary = FakeModel("Sure! The label is bug.")
    backup = FakeModel('{"label": "bug"}')
    step = with_fallback(
        Step(primary, "primary") | parse_json,
        Step(backup, "backup") | parse_json,
    )
    assert step.name == "with_fallback(primary | parse_json, backup | parse_json)"
    assert step.invoke("messages") == {"label": "bug"}, (
        "the primary's reply failed to parse inside the wrapped chain, so the backup ran"
    )
    assert backup.calls == ["messages"], "the fallback restarts from the chain's own input"


def test_fallbacks_can_nest():
    third = FakeModel("from third")
    step = with_fallback(
        Step(FakeModel(TimeoutError()), "first"),
        with_fallback(Step(FakeModel(ConnectionError()), "second"), Step(third, "third")),
    )
    assert step.invoke("hi") == "from third"
    assert step.name == "with_fallback(first, with_fallback(second, third))"


# The whole chain


def test_prompt_model_parser_chain_with_a_fallback_model():
    primary = FakeModel(TimeoutError("read timed out"), '```json\n{"label": "billing"}\n```')
    backup = FakeModel('{"label": "bug"}', '{"label": "other"}')
    chain = prompt(TRIAGE, system=SYSTEM) | with_fallback(
        Step(primary, "primary") | parse_json,
        Step(backup, "backup") | parse_json,
    )
    assert chain.name == "prompt | with_fallback(primary | parse_json, backup | parse_json)"

    first = chain.invoke({"product": "Acme Mail", "ticket": "Search is broken."})
    assert first == {"label": "bug"}, "the primary timed out, so the backup answered"
    assert primary.calls == backup.calls == [triage_messages("Search is broken.")], (
        "both models got the same rendered messages"
    )

    second = chain.invoke({"product": "Acme Mail", "ticket": "I was charged twice."})
    assert second == {"label": "billing"}, "the primary works again on the next call"
    assert len(backup.calls) == 1, "the backup wasn't needed the second time"
    assert json.dumps(second) == '{"label": "billing"}'


def test_the_same_chain_can_run_many_times():
    chain = Step(add_one) | double | Step(str)
    assert [chain.invoke(x) for x in range(4)] == ["2", "4", "6", "8"]
