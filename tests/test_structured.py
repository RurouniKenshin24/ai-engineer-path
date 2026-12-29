"""Getting a validated object out of a model's reply."""

import pytest
from fakes import FakeProvider
from pydantic import BaseModel

from aep.ai.base import AIError, AIRequest, Message
from aep.ai.redact import REDACTED
from aep.ai.structured import complete_json


class Answer(BaseModel):
    a: int


REQUEST = AIRequest(system="Grade it.", messages=(Message("user", "go"),), max_tokens=100)


def test_complete_json_asks_for_the_schema():
    provider = FakeProvider(['{"a": 1}'])
    assert complete_json(provider, REQUEST, Answer) == Answer(a=1)
    [sent] = provider.requests
    assert sent.system.startswith("Grade it.\n\n") and "JSON" in sent.system
    assert '"properties": {"a"' in sent.system
    assert sent.messages == REQUEST.messages and sent.max_tokens == 100


def test_complete_json_retries_once():
    provider = FakeProvider(["nope", '{"a": 1}'])
    assert complete_json(provider, REQUEST, Answer).a == 1
    assert len(provider.requests) == 2
    reply, correction = provider.requests[1].messages[1:]
    assert reply == Message("assistant", "nope")
    assert correction.role == "user" and "no JSON object" in correction.text


@pytest.mark.parametrize(
    "reply",
    [
        '```json\n{"a": 1}\n```',
        'Here you go:\n```\n{"a": 1}\n```\nHope that helps {really}.',
        'Set {name} first. {"a": 1} {"a": 2}',
    ],
)
def test_complete_json_reads_fenced_json(reply):
    assert complete_json(FakeProvider([reply]), REQUEST, Answer).a == 1


def test_a_broken_object_is_not_replaced_by_one_inside_it():
    class Lax(BaseModel):
        a: int = 0

    provider = FakeProvider(['{"outer": {"a": 5}, }', '{"a": 2}'])
    assert complete_json(provider, REQUEST, Lax).a == 2


def test_the_validation_error_sent_back_is_redacted_and_cut():
    key = "sk-ant-api03-" + "k" * 40
    provider = FakeProvider(['{"a": "' + key + " x" * 2000 + '"}', '{"a": 1}'])
    complete_json(provider, REQUEST, Answer)
    correction = provider.requests[1].messages[-1].text
    assert key not in correction and REDACTED in correction
    assert len(correction) < 1200


def test_an_empty_reply_is_not_sent_back_empty():
    provider = FakeProvider(["", '{"a": 1}'])
    complete_json(provider, REQUEST, Answer)
    assert provider.requests[1].messages[1].text == "(no text)"


def test_two_bad_replies_raise():
    provider = FakeProvider(['{"a": "x"}', "nope"])
    with pytest.raises(AIError, match="The model didn't return valid data."):
        complete_json(provider, REQUEST, Answer)
    assert len(provider.requests) == 2


@pytest.mark.parametrize("reply", ['{"a": 1}', '{"a":'])
def test_a_cut_off_reply_is_an_error_without_a_retry(reply):
    provider = FakeProvider([reply])
    provider.truncated = True
    with pytest.raises(AIError, match="cut off") as error:
        complete_json(provider, REQUEST, Answer)
    # It fits a stop at the output limit and one at the context window alike.
    assert error.value.hint == (
        "The reply reached the model's length or context limit. Try a shorter input, or choose a"
        " model with larger limits with `practice setup`."
    )
    assert len(provider.requests) == 1


def test_a_cut_off_retry_is_an_error_too():
    class CutsTheSecondReply(FakeProvider):
        def stream(self, req):
            self.truncated = bool(self.requests)
            return super().stream(req)

    provider = CutsTheSecondReply(["nope", '{"a": 1}'])
    with pytest.raises(AIError, match="cut off"):
        complete_json(provider, REQUEST, Answer)
    assert len(provider.requests) == 2
