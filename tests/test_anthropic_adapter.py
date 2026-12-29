"""The Claude adapter, against a fake SDK client: nothing here reaches a network.

The fake client's `messages.stream(**kw)` (and `beta.messages.stream(**kw)`) records `kw` and
returns a context manager whose stream has `text_stream` and `get_final_message()`, as the
SDK's does. The final messages are the SDK's own types, so the field names are checked too.

The keys are made up and built by concatenation, so no key-shaped string sits in the source.
"""

import base64
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from fakes import FakeUI

anthropic = pytest.importorskip("anthropic")  # an optional extra: skipped without it
import httpx2  # the SDK's HTTP library
from anthropic.types import Message as SDKMessage
from anthropic.types.beta import BetaMessage

from aep import setup_flow
from aep.ai.anthropic_adapter import NO_SYSTEM_INFO, AnthropicProvider, build_params
from aep.ai.base import (
    AIError,
    AIRequest,
    AIResponse,
    Attachment,
    AuthError,
    Citation,
    ConnectionFailed,
    Done,
    Message,
    RateLimitError,
    TextDelta,
    Usage,
    complete,
)
from aep.ai.capabilities import DEFAULT_MODELS, Capabilities
from aep.ai.keys import find_key, store_key
from aep.ai.redact import REDACTED, install_global_redaction, redact
from aep.config import PROVIDERS, AppConfig

KEY = "sk-ant-api03-" + "k" * 40
MODEL = "claude-opus-5-5"  # a sample model, one that asks for the server-side fallback
WEB_TOOLS = [
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 5},
    # Capped, as web search is: each fetch bills the page's tokens as input.
    {
        "type": "web_fetch_20260318",
        "name": "web_fetch",
        "max_uses": 3,
        "max_content_tokens": 20_000,
    },
]
FALLBACK_MODELS = [  # those up to Opus level with a server-side fallback
    "claude-opus-5-6",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-6",
    "claude-sonnet-5-5",
]


def req(text, *, attachments=(), web=False, history=(), max_tokens=4096):
    return AIRequest(
        system="You are a tutor.",
        messages=(*history, Message("user", text)),
        attachments=attachments,
        web_search=web,
        max_tokens=max_tokens,
    )


# --- The fake SDK client -------------------------------------------------------------------


def text_block(text, *citations):
    return {"type": "text", "text": text, "citations": list(citations) or None}


def web_citation(url, title):
    return {
        "type": "web_search_result_location",
        "url": url,
        "title": title,
        "cited_text": "…",
        "encrypted_index": "e",
    }


def fetched(url, title, *, tool_use_id="srvtoolu_f"):
    """A web_fetch_tool_result holding the page web fetch read."""
    page = {
        "type": "document",
        "source": {"type": "text", "media_type": "text/plain", "data": "Page text."},
        "title": title,
    }
    return {
        "type": "web_fetch_tool_result",
        "tool_use_id": tool_use_id,
        "content": {"type": "web_fetch_result", "url": url, "content": page},
    }


def final(*blocks, stop_reason="end_turn", usage=None, container=None, beta=True):
    """A final message as the SDK builds it: a BetaMessage from beta.messages, else a Message."""
    data = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": list(blocks),
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": usage or {"input_tokens": 10, "output_tokens": 5},
    }
    if container is not None:
        data["container"] = {"id": container, "expires_at": "2026-12-22T00:00:00Z"}
    return (BetaMessage if beta else SDKMessage).model_validate(data)


@dataclass
class Round:
    """One request: the text it streams, then its final message or an error."""

    texts: list[str] = field(default_factory=list)
    message: object = None
    error: Exception | None = None  # raised when the request is made (entering the `with`)
    error_mid_stream: Exception | None = None  # raised after the texts


class FakeStream:
    def __init__(self, round_: Round) -> None:
        self._round = round_

    @property
    def text_stream(self) -> Iterator[str]:
        yield from self._round.texts
        if self._round.error_mid_stream is not None:
            raise self._round.error_mid_stream

    def get_final_message(self):
        return self._round.message


class FakeStreamManager:
    def __init__(self, round_: Round) -> None:
        self.round = round_
        self.closed = False

    def __enter__(self) -> FakeStream:
        if self.round.error is not None:
            raise self.round.error
        return FakeStream(self.round)

    def __exit__(self, *exc_info) -> None:
        self.closed = True


class FakeMessages:
    def __init__(self, client: "FakeClient", endpoint: str) -> None:
        self._client = client
        self._endpoint = endpoint

    def stream(self, **kw) -> FakeStreamManager:
        self._client.calls.append((self._endpoint, kw))
        if not self._client.rounds:
            raise AssertionError("unexpected request")
        manager = FakeStreamManager(self._client.rounds.pop(0))
        self._client.managers.append(manager)
        return manager


class FakeClient:
    def __init__(self, *rounds: Round) -> None:
        self.rounds = list(rounds)
        self.calls: list[tuple[str, dict]] = []
        self.managers: list[FakeStreamManager] = []
        self.messages = FakeMessages(self, "messages")
        self.beta = SimpleNamespace(messages=FakeMessages(self, "beta.messages"))


def provider(
    *rounds: Round, model=MODEL, key=KEY, **kwargs
) -> tuple[AnthropicProvider, FakeClient]:
    client = FakeClient(*rounds)
    return AnthropicProvider(model, key, client=client, **kwargs), client


def api_error(cls, status, message, body=None):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(message, response=httpx2.Response(status, request=request), body=body)


# --- build_params --------------------------------------------------------------------------


def test_text_only_params():
    p = build_params("claude-opus-5-5", req("hi"), effort="medium")
    assert p["thinking"] == {"type": "adaptive"} and p["output_config"] == {"effort": "medium"}
    assert "tools" not in p and p["messages"][-1]["content"][-1] == {"type": "text", "text": "hi"}
    assert p["model"] == "claude-opus-5-5"
    assert p["max_tokens"] == 4096
    assert p["system"] == "You are a tutor."


def test_earlier_messages_go_first_in_order():
    history = (Message("user", "first"), Message("assistant", "reply"))
    p = build_params(MODEL, req("now", history=history, max_tokens=16), effort="low")
    assert p["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "first"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "reply"}]},
        {"role": "user", "content": [{"type": "text", "text": "now"}]},
    ]
    assert p["max_tokens"] == 16
    assert p["output_config"] == {"effort": "low"}


def test_attachments_and_web_search(sample_pdf, sample_png):
    img, pdf = Attachment.from_path(sample_png), Attachment.from_path(sample_pdf)
    p = build_params("claude-opus-5-5", req("x", attachments=(img, pdf), web=True), effort="medium")
    assert [b["type"] for b in p["messages"][-1]["content"]] == ["image", "document", "text"]
    assert p["tools"][0]["type"] == "web_search_20260318"

    image, document, _ = p["messages"][-1]["content"]
    assert image["source"] == {
        "type": "base64",
        "media_type": "image/png",
        "data": base64.standard_b64encode(sample_png.read_bytes()).decode("ascii"),
    }
    assert document["source"] == {
        "type": "base64",
        "media_type": "application/pdf",
        "data": base64.standard_b64encode(sample_pdf.read_bytes()).decode("ascii"),
    }
    assert p["tools"] == WEB_TOOLS


def test_web_search_brings_both_server_tools_and_no_search_brings_neither():
    # Web search and web fetch both ride on the one web_search flag.
    assert build_params(MODEL, req("x", web=True), effort="medium")["tools"] == WEB_TOOLS
    assert "tools" not in build_params(MODEL, req("x", web=False), effort="medium")


def test_attachments_go_on_the_last_user_message(sample_png):
    img = Attachment.from_path(sample_png)
    request = AIRequest(
        system="s",
        messages=(Message("user", "look"), Message("assistant", "ok")),
        attachments=(img,),
    )
    p = build_params(MODEL, request, effort="medium")
    assert [b["type"] for b in p["messages"][0]["content"]] == ["image", "text"]
    assert p["messages"][1]["content"] == [{"type": "text", "text": "ok"}]


@pytest.mark.parametrize("model", FALLBACK_MODELS)
def test_models_with_a_server_side_fallback_ask_for_it(model):
    p = build_params(model, req("hi"), effort="medium")
    assert p["betas"] == ["server-side-fallback-2026-07-01"]
    assert p["fallbacks"] == "default"


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-opus-4-8", "claude-fable-5-2"])
def test_other_models_send_no_fallback_keys(model):
    p = build_params(model, req("hi"), effort="medium")
    assert "betas" not in p and "fallbacks" not in p


# --- The provider --------------------------------------------------------------------------


def test_name_model_and_capabilities():
    p, _ = provider()
    assert p.name == "anthropic" and p.model == MODEL
    assert p.capabilities() == Capabilities(images=True, pdf=True, web_search=True)


def test_builds_the_sdk_client_with_the_key(monkeypatch):
    built = []
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: built.append(kw) or FakeClient())
    AnthropicProvider(MODEL, KEY)
    assert built == [
        {
            "api_key": KEY,
            "base_url": "https://api.anthropic.com",
            "default_headers": NO_SYSTEM_INFO,
        }
    ]


def test_the_key_goes_only_to_anthropic_whatever_anthropic_base_url_says(monkeypatch):
    # The SDK reads ANTHROPIC_BASE_URL even with an explicit key. Building the
    # client makes no network call.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere.example")
    base_url = AnthropicProvider(MODEL, KEY)._client.base_url
    assert (base_url.scheme, base_url.host) == ("https", "api.anthropic.com")


def test_stream_yields_text_then_done_with_citations():
    message = final(
        {"type": "thinking", "thinking": "", "signature": "sig"},
        text_block("Lists are ", web_citation("https://a.example", "A")),
        {
            "type": "server_tool_use",
            "id": "srvtoolu_1",
            "name": "web_search",
            "input": {"query": "lists"},
        },
        text_block(
            "mutable.",
            web_citation("https://b.example", None),
            web_citation("https://a.example", "A again"),
        ),
        usage={
            "input_tokens": 120,
            "output_tokens": 30,
            "server_tool_use": {"web_search_requests": 2, "web_fetch_requests": 0},
        },
    )
    p, client = provider(Round(["Lists are ", "mutable."], message))

    events = list(p.stream(req("Are lists mutable?", web=True)))

    assert events == [
        TextDelta("Lists are "),
        TextDelta("mutable."),
        Done(
            AIResponse(
                "Lists are mutable.",
                citations=(Citation("https://a.example", "A"), Citation("https://b.example")),
                usage=Usage(input_tokens=120, output_tokens=30, web_searches=2),
            )
        ),
    ]
    endpoint, kw = client.calls[0]
    assert endpoint == "beta.messages"  # claude-opus-5-5 asks for the server-side fallback
    assert kw == build_params(MODEL, req("Are lists mutable?", web=True), effort="medium")
    assert client.managers[0].closed


@pytest.mark.parametrize("beta", [True, False], ids=["beta.messages", "messages"])
def test_pages_web_fetch_read_are_sources(beta):
    # A citation into a fetched page is a char_location or page_location: it holds a
    # document_index, not a URL. The page itself comes from its web_fetch_result.
    message = final(
        {"type": "server_tool_use", "id": "srvtoolu_f", "name": "web_fetch", "input": {}},
        fetched("https://docs.example/page", "The page"),
        {
            "type": "web_fetch_tool_result",
            "tool_use_id": "srvtoolu_g",
            "content": {"type": "web_fetch_tool_result_error", "error_code": "url_not_accessible"},
        },
        fetched("https://docs.example/paper.pdf", None, tool_use_id="srvtoolu_h"),
        text_block(
            "It says so.",
            web_citation("https://docs.example/page", "Same page, from a search"),
            web_citation("https://search.example", "Search hit"),
        ),
        beta=beta,
    )
    model = MODEL if beta else "claude-haiku-5-5"
    p, _ = provider(Round(["It says so."], message), model=model)

    assert complete(p, req("Read https://docs.example/page", web=True)).citations == (
        Citation("https://docs.example/page", "The page"),
        Citation("https://docs.example/paper.pdf"),
        Citation("https://search.example", "Search hit"),
    )


def test_models_without_a_fallback_use_the_plain_endpoint():
    p, client = provider(
        Round(["hi"], final(text_block("hi"), beta=False)), model="claude-haiku-5-5"
    )
    assert complete(p, req("hello")).text == "hi"
    endpoint, kw = client.calls[0]
    assert endpoint == "messages"
    assert "betas" not in kw and "fallbacks" not in kw


def test_effort_is_passed_on():
    p, client = provider(Round(["hi"], final(text_block("hi"))), effort="low")
    complete(p, req("hello"))
    assert client.calls[0][1]["output_config"] == {"effort": "low"}


def test_fallback_blocks_are_not_part_of_the_text():
    fallback = {
        "type": "fallback",
        "from": {"model": MODEL},
        "to": {"model": "claude-opus-5"},
        "trigger": {"type": "refusal", "category": "cyber"},
    }
    message = final(text_block("Part one, "), fallback, text_block("part two."))
    p, _ = provider(Round(["Part one, ", "part two."], message))
    assert complete(p, req("x")).text == "Part one, part two."


def test_refusal_raises_ai_error():
    p, client = provider(Round(["I can"], final(text_block("I can"), stop_reason="refusal")))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "The model declined this request."
    assert type(error.value) is AIError
    assert client.managers[0].closed


def test_a_max_tokens_stop_without_text_is_an_empty_reply():
    # The setup test call asks for 16 tokens; Opus 5.5 can spend them all thinking.
    message = final(
        {"type": "thinking", "thinking": "", "signature": "sig"}, stop_reason="max_tokens"
    )
    p, _ = provider(Round([], message))
    assert list(p.stream(req("ping", max_tokens=16))) == [
        Done(AIResponse("", usage=Usage(10, 5), truncated=True))
    ]


def test_a_reply_cut_off_at_max_tokens_keeps_its_text_and_says_so():
    cut_off = final(text_block("Step 1. Sort"), stop_reason="max_tokens")
    p, _ = provider(Round(["Step 1. Sort"], cut_off))
    response = complete(p, req("walk me through it"))
    assert (response.text, response.truncated) == ("Step 1. Sort", True)

    p, _ = provider(Round(["Done."], final(text_block("Done."))))  # end_turn
    assert complete(p, req("x")).truncated is False


@pytest.mark.parametrize("beta", [False, True])
def test_a_reply_that_reaches_the_context_window_is_cut_off_too(beta):
    """On Claude 4.5 and newer a generation that reaches the context window stops with
    model_context_window_exceeded: what came is a reply cut off part way, as at max_tokens."""
    cut_off = final(
        text_block("Step 1. Sort"), stop_reason="model_context_window_exceeded", beta=beta
    )
    model = MODEL if beta else "claude-haiku-5-5"  # the beta endpoint, or the plain one
    p, _ = provider(Round(["Step 1. Sort"], cut_off), model=model)
    response = complete(p, req("walk me through it"))
    assert (response.text, response.truncated) == ("Step 1. Sort", True)


def test_a_context_window_stop_without_text_is_an_empty_reply():
    message = final(
        {"type": "thinking", "thinking": "", "signature": "sig"},
        stop_reason="model_context_window_exceeded",
    )
    p, _ = provider(Round([], message))
    assert list(p.stream(req("ping"))) == [Done(AIResponse("", usage=Usage(10, 5), truncated=True))]


def test_prep_refuses_and_the_tutor_notes_a_reply_cut_off_at_the_context_window(make_ai_ctx):
    """What reads `truncated` treats this stop as it treats max_tokens."""
    from pydantic import BaseModel

    from aep import services
    from aep.ai.structured import complete_json

    class Answer(BaseModel):
        answer: str

    def cut_off() -> Round:
        stop = "model_context_window_exceeded"
        return Round(['{"answer": "par'], final(text_block('{"answer": "par'), stop_reason=stop))

    p, _ = provider(cut_off())
    with pytest.raises(AIError, match="The reply was cut off before the data was complete."):
        complete_json(p, req("x"), Answer)

    ctx = make_ai_ctx([])
    ctx.config = AppConfig("anthropic", MODEL)
    ctx.provider_factory = lambda cfg: provider(cut_off())[0]
    response = services.ask(ctx, "what is a heap?")
    assert response.truncated
    assert response.notes == ("The reply was cut off at the length limit.",)


RETENTION = (
    "In order to access this model, your organization or workspace must have data retention"
    " enabled."
)


@pytest.mark.parametrize("mid_stream", [False, True])
@pytest.mark.parametrize(
    ("model", "name"),
    [("claude-opus-5-6", "Claude Opus 5.6"), ("claude-future-9", "claude-future-9")],
)
def test_a_model_that_needs_data_retention_gets_a_plain_hint(mid_stream, model, name):
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": RETENTION}}
    if mid_stream:
        sdk_error = api_error(anthropic.APIStatusError, 200, RETENTION, body)
        round_ = Round(["partial"], error_mid_stream=sdk_error)
    else:
        round_ = Round(error=api_error(anthropic.BadRequestError, 400, f"400 {RETENTION}", body))
    p, _ = provider(round_, model=model)
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == (
        f"{name} needs 30-day data retention on your Anthropic organization or workspace."
    )
    assert error.value.hint == (
        "Turn it on there, or choose another model with `practice setup`, such as"
        " claude-opus-5-5 or claude-sonnet-5-6."
    )
    assert_hides_provider_text(error.value)


def test_pause_turn_continues_with_the_paused_content():
    paused = final(
        text_block("Searching… ", web_citation("https://a.example", "A")),
        {
            "type": "server_tool_use",
            "id": "srvtoolu_1",
            "name": "web_search",
            "input": {"query": "q"},
        },
        stop_reason="pause_turn",
        usage={
            "input_tokens": 100,
            "output_tokens": 10,
            "server_tool_use": {"web_search_requests": 1, "web_fetch_requests": 0},
        },
        container="container_1",
    )
    done = final(
        text_block("found it.", web_citation("https://a.example", "A")),
        usage={"input_tokens": 200, "output_tokens": 20},
    )
    p, client = provider(Round(["Searching… "], paused), Round(["found it."], done))

    events = list(p.stream(req("q", web=True)))

    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Searching… ", "found it."]
    assert events[-1] == Done(
        AIResponse(
            "Searching… found it.",
            citations=(Citation("https://a.example", "A"),),
            usage=Usage(input_tokens=300, output_tokens=30, web_searches=1),
        )
    )
    first, second = (kw for _, kw in client.calls)
    assert "container" not in first
    assert second["messages"] == [
        *first["messages"],
        {"role": "assistant", "content": paused.content},
    ]
    assert second["container"] == "container_1"
    assert {k: v for k, v in second.items() if k not in ("messages", "container")} == {
        k: v for k, v in first.items() if k != "messages"
    }
    assert all(manager.closed for manager in client.managers)


def test_pause_turn_continues_at_most_three_times():
    rounds = [
        Round([f"part {n}. "], final(text_block(f"part {n}. "), stop_reason="pause_turn"))
        for n in range(4)
    ]
    p, client = provider(*rounds)  # a fifth request would fail: the fake has no fifth round

    response = complete(p, req("q", web=True))

    assert len(client.calls) == 4
    assert response.text == "part 0. part 1. part 2. part 3. "
    assert response.notes == (
        "Claude was still searching after 3 continuations, so this reply may be incomplete.",
    )


def test_closing_stream_early_closes_http_stream():
    p, client = provider(Round(["a", "b", "c"], final(text_block("abc"))))
    events = p.stream(req("x"))
    assert next(events) == TextDelta("a")
    assert not client.managers[0].closed
    events.close()
    assert client.managers[0].closed


# --- Errors --------------------------------------------------------------------------------


def assert_hides_provider_text(error: BaseException) -> None:
    """Nothing the SDK said rides along in a chained exception."""
    assert error.__cause__ is None and error.__suppress_context__


def test_auth_error_is_mapped_and_redacted():
    sdk_error = api_error(anthropic.AuthenticationError, 401, f"401 invalid x-api-key {KEY}")
    p, _ = provider(Round(error=sdk_error))
    with pytest.raises(AuthError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Claude rejected the key."
    assert error.value.hint == "Run `practice setup`."
    assert KEY not in repr(error.value.args)
    assert_hides_provider_text(error.value)


@pytest.mark.parametrize("mid_stream", [False, True])
def test_rate_limit_is_mapped(mid_stream):
    if mid_stream:  # an error event in the stream: a general class with the error's type
        body = {"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}}
        sdk_error = api_error(anthropic.APIStatusError, 200, "slow down", body)
        round_ = Round(["partial"], error_mid_stream=sdk_error)
    else:
        round_ = Round(error=api_error(anthropic.RateLimitError, 429, "429 slow down"))
    p, client = provider(round_)
    with pytest.raises(RateLimitError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Claude is rate-limiting requests; try again in a minute."
    assert_hides_provider_text(error.value)
    # A request that fails opens no stream; one that fails mid-stream has it closed.
    assert client.managers[0].closed is mid_stream


def test_the_monthly_spend_cap_is_not_called_a_rate_limit():
    body = {
        "type": "error",
        "error": {
            "type": "rate_limit_error",
            "message": "You have reached your monthly usage limit.",
            "details": {"error_code": "enforced_spend_limit_reached"},
        },
    }
    sdk_error = api_error(
        anthropic.EnforcedSpendLimitReachedError, 429, "429 monthly usage limit", body
    )
    p, _ = provider(Round(error=sdk_error))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "429 monthly usage limit"


@pytest.mark.parametrize("cls", ["APIConnectionError", "APITimeoutError"])
def test_connection_failure_is_mapped(cls):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    p, _ = provider(Round(error=getattr(anthropic, cls)(request=request)))
    with pytest.raises(ConnectionFailed) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Couldn't reach Claude."
    assert_hides_provider_text(error.value)


def test_other_api_errors_keep_their_message_redacted():
    sdk_error = api_error(anthropic.BadRequestError, 400, f"400 bad request, key {KEY}")
    p, _ = provider(Round(error=sdk_error))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == f"400 bad request, key {REDACTED}"
    assert_hides_provider_text(error.value)


def test_the_key_is_redacted_whatever_its_shape():
    odd_key = "plain" + "x" * 20  # not shaped like any provider's key
    sdk_error = api_error(anthropic.InternalServerError, 500, f"500 oops {odd_key}")
    p, _ = provider(Round(error=sdk_error), key=odd_key)
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == f"500 oops {REDACTED}"


# --- The real SDK, over a mock transport ---------------------------------------------------


def sse(*events: dict) -> str:
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)


def ok_reply() -> str:
    """A streamed reply that says "OK"."""
    start = final(beta=False).model_dump(mode="json") | {"stop_reason": None}
    return sse(
        {"type": "message_start", "message": start},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "O"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "K"}},
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 2},
        },
        {"type": "message_stop"},
    )


def mock_http(sent: list) -> httpx2.Client:
    """An HTTP client that records each request and answers it with ok_reply()."""

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, text=ok_reply(), headers={"content-type": "text/event-stream"})

    return httpx2.Client(transport=httpx2.MockTransport(handle))


def test_the_real_sdk_takes_the_params_and_streams_the_reply():
    # The fakes above take any keyword; this checks the installed SDK knows them all.
    sent = []
    client = anthropic.Anthropic(api_key=KEY, http_client=mock_http(sent), max_retries=0)

    events = list(AnthropicProvider(MODEL, KEY, client=client).stream(req("ping", web=True)))

    assert events == [TextDelta("O"), TextDelta("K"), Done(AIResponse("OK", usage=Usage(10, 2)))]
    (request,) = sent
    assert request.headers["anthropic-beta"] == "server-side-fallback-2026-07-01"
    body = json.loads(request.content)
    expected = build_params(MODEL, req("ping", web=True), effort="medium")
    assert body == {k: v for k, v in expected.items() if k != "betas"} | {"stream": True}
    assert body["tools"] == WEB_TOOLS  # web fetch goes over the wire, with no beta for it


ENVIRONMENT_HEADERS = "Authorization: Bearer ENVTOKEN\nX-Extra: 1\nx-api-key: ENVTOKEN"


def test_the_sdk_keeps_environment_headers_where_the_adapter_drops_them(monkeypatch):
    # The adapter drops ANTHROPIC_CUSTOM_HEADERS through the SDK's private _custom_headers, as
    # no public option does it. An SDK that moves them fails here first.
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", ENVIRONMENT_HEADERS)
    client = anthropic.Anthropic(api_key=KEY, base_url="https://api.anthropic.com")
    assert client._custom_headers == {
        "Authorization": "Bearer ENVTOKEN",
        "X-Extra": "1",
        "x-api-key": "ENVTOKEN",
    }
    assert AnthropicProvider(MODEL, KEY)._client._custom_headers == NO_SYSTEM_INFO


SYSTEM_INFO = ("x-stainless-os", "x-stainless-arch", "x-stainless-runtime")
SYSTEM_INFO += ("x-stainless-runtime-version",)


def test_the_sdk_on_its_own_sends_this_machines_os_cpu_and_python():
    # What the adapter's client leaves out, below: a new SDK that stops sending them, or
    # renames them, fails here first.
    sent = []
    client = anthropic.Anthropic(api_key=KEY, http_client=mock_http(sent), max_retries=0)
    complete(AnthropicProvider("claude-haiku-5-5", KEY, client=client), req("ping"))
    (request,) = sent
    assert all(request.headers.get(name) for name in SYSTEM_INFO)


def test_no_request_says_which_os_cpu_or_python_this_machine_has(monkeypatch):
    """The SDK's client, built by the adapter, sends the request without them."""
    sent = []
    http = mock_http(sent)
    sdk_client = anthropic.Anthropic
    monkeypatch.setattr(
        anthropic, "Anthropic", lambda **kw: sdk_client(**kw, http_client=http, max_retries=0)
    )

    assert complete(AnthropicProvider("claude-haiku-5-5", KEY), req("ping")).text == "OK"

    (request,) = sent
    names = {name.lower() for name in request.headers}
    assert names.isdisjoint(SYSTEM_INFO)
    assert request.headers["x-stainless-lang"] == "python"  # the SDK's other headers stay
    assert KEY in " ".join(request.headers.values())


def test_only_the_learners_key_goes_out_whatever_the_environment_adds(monkeypatch):
    # A custom Authorization from the environment would replace the key, and any
    # other custom header would ride along. The SDK's own client, built by the adapter.
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", ENVIRONMENT_HEADERS)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token-from-env-" + "t" * 20)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere.example")
    sent = []
    http = mock_http(sent)
    sdk_client = anthropic.Anthropic
    monkeypatch.setattr(
        anthropic, "Anthropic", lambda **kw: sdk_client(**kw, http_client=http, max_retries=0)
    )

    assert complete(AnthropicProvider("claude-haiku-5-5", KEY), req("ping")).text == "OK"

    (request,) = sent
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    credentials = [
        *request.headers.get_list("authorization"),
        *request.headers.get_list("x-api-key"),
    ]
    assert credentials and all(KEY in credential for credential in credentials)
    assert "x-extra" not in request.headers
    values = " ".join(request.headers.values())
    assert "ENVTOKEN" not in values and "from-env" not in values


# --- Through practice setup ----------------------------------------------------------------


def test_the_setup_test_call_reaches_the_adapter(monkeypatch):
    store_key("anthropic", KEY)
    client = FakeClient(Round(["OK"], final(text_block("OK"))))
    built = []
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: built.append(kw) or client)

    assert setup_flow.default_test_call(AppConfig("anthropic", MODEL)) == "OK"
    assert [(kw["api_key"], kw["base_url"]) for kw in built] == [(KEY, "https://api.anthropic.com")]
    assert client.calls[0][1]["max_tokens"] == 16


def test_an_empty_reply_cut_off_at_the_setup_limit_still_connects(ctx, monkeypatch):
    # Thinking counts toward max_tokens, so the 16-token test call can be all thinking. The
    # call succeeded: the key, the model and the address work.
    message = final(
        {"type": "thinking", "thinking": "", "signature": "sig"}, stop_reason="max_tokens"
    )
    client = FakeClient(Round([], message))
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: client)
    ctx.ui = FakeUI(choices=[PROVIDERS.index("anthropic"), None], secrets=[KEY])

    setup_flow.run_setup(ctx, test_call=setup_flow.default_test_call)

    model = DEFAULT_MODELS["anthropic"]
    assert f"✓ Connected to Claude (Anthropic) ({model})" in ctx.ui.text
    ((_, kw),) = client.calls
    assert (kw["model"], kw["max_tokens"]) == (model, 16)


# --- Live (paid; run by hand) --------------------------------------------------------------


@pytest.mark.live
def test_live_round_trip():
    """Runs only with `-m live`, with a real key; it costs a few tokens.

    The key never reaches pytest's output. pytest prints the arguments of the frames in a
    traceback, so a failure is reported as one redacted line without one; the assertion
    names only the reply; and log records are redacted as they are made.
    """
    found = find_key("anthropic")  # registers the key with redact, too
    if found is None:
        pytest.skip("No Claude key: run `practice setup` or set ANTHROPIC_API_KEY.")
    install_global_redaction()  # conftest undoes it after the test
    try:
        provider = AnthropicProvider(DEFAULT_MODELS["anthropic"], found[0])  # what setup picks
        reply = complete(provider, req("Reply with the word OK.")).text
    except Exception as error:  # noqa: BLE001 - whatever it is, report it without a traceback
        pytest.fail(redact(f"{type(error).__name__}: {error}"), pytrace=False)
    assert "OK" in reply


# A question that only a search answers well, so the model searches and cites what it read.
LIVE_SEARCH_QUESTION = (
    "Search the web: what is the newest stable Python release listed on python.org today? "
    "Answer in one sentence and cite the page you used."
)


@pytest.mark.live
def test_live_web_search_cites_its_sources():
    """Runs only with `-m live`, with a real key. It costs tokens, the pages read among
    them, and up to five web searches; Claude may also fetch a page.

    It asks a real question that needs a search, as `practice ask --web` does, and checks that
    the real reply lists sources: that the adapter reads them from where the API puts them.
    The key stays out of the output, as in test_live_round_trip.
    """
    found = find_key("anthropic")  # registers the key with redact, too
    if found is None:
        pytest.skip("No Claude key: run `practice setup` or set ANTHROPIC_API_KEY.")
    install_global_redaction()  # conftest undoes it after the test
    provider = AnthropicProvider(DEFAULT_MODELS["anthropic"], found[0])  # what setup picks
    try:
        response = complete(provider, req(LIVE_SEARCH_QUESTION, web=True))
    except Exception as error:  # noqa: BLE001 - whatever it is, report it without a traceback
        pytest.fail(redact(f"{type(error).__name__}: {error}"), pytrace=False)
    citations = response.citations
    assert citations, "Claude's reply came back without sources."
