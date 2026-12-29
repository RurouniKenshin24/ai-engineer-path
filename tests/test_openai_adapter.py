"""The OpenAI, OpenRouter and LiteLLM-proxy adapters, against fake SDK clients: nothing here
reaches a network.

The fake client's `responses.create(**kw)` and `chat.completions.create(**kw)` record `kw` and
return a context manager that yields the events or chunks, as the SDK's Stream does. The
events and chunks are the SDK's own types, so the field names are checked too.

The keys are made up and built by concatenation, so no key-shaped string sits in the source.
"""

import base64
import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Self

import pytest
from fakes import FakeUI

openai = pytest.importorskip("openai")  # an optional extra: skipped without it
import httpx2  # the SDK's HTTP library
from openai.types.chat import ChatCompletionChunk
from openai.types.responses import ResponseStreamEvent
from pydantic import TypeAdapter

from aep import setup_flow
from aep.ai import openai_adapter
from aep.ai.base import (
    AIError,
    AIRequest,
    AIResponse,
    Attachment,
    AuthError,
    CapabilityError,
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
from aep.ai.keys import KEY_ENV_VARS, find_key, store_key
from aep.ai.openai_adapter import (
    NO_SYSTEM_INFO,
    OPENROUTER_BASE_URL,
    OpenAICompatProvider,
    OpenAIResponsesProvider,
    build_chat_params,
    build_responses_params,
)
from aep.ai.redact import REDACTED, install_global_redaction, redact
from aep.config import RUNTIME_LABELS, AppConfig

KEY = "sk-proj-" + "k" * 40
MODEL = "gpt-test-1"
PROXY = "https://proxy.example:4000/v1"
# On the Exa engine, which honours max_results: native search ignores it (2026-12-25).
OPENROUTER_WEB_SEARCH = {
    "type": "openrouter:web_search",
    "parameters": {"engine": "exa", "max_results": 5},
}


def req(text, *, attachments=(), web=False, history=(), max_tokens=4096):
    return AIRequest(
        system="You are a tutor.",
        messages=(*history, Message("user", text)),
        attachments=attachments,
        web_search=web,
        max_tokens=max_tokens,
    )


def data_url(path, media_type):
    return f"data:{media_type};base64," + base64.standard_b64encode(path.read_bytes()).decode()


# --- The fake SDK client -------------------------------------------------------------------


@dataclass
class Reply:
    """One request: the events or chunks it streams, or an error."""

    items: list = field(default_factory=list)
    error: Exception | None = None  # raised by create(): the request failed
    error_mid_stream: Exception | None = None  # raised after the items


class FakeStream:
    """What create(stream=True) returns: a context manager to iterate, as the SDK's Stream."""

    def __init__(self, reply: Reply) -> None:
        self._reply = reply
        self.closed = False

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info) -> None:
        self.closed = True

    def __iter__(self):
        yield from self._reply.items
        if self._reply.error_mid_stream is not None:
            raise self._reply.error_mid_stream


class FakeEndpoint:
    def __init__(self, client: "FakeClient", endpoint: str) -> None:
        self._client = client
        self._endpoint = endpoint

    def create(self, **kw) -> FakeStream:
        self._client.calls.append((self._endpoint, kw))
        if not self._client.replies:
            raise AssertionError("unexpected request")
        reply = self._client.replies.pop(0)
        if reply.error is not None:
            raise reply.error
        stream = FakeStream(reply)
        self._client.streams.append(stream)
        return stream


class FakeClient:
    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, dict]] = []
        self.streams: list[FakeStream] = []
        self.responses = FakeEndpoint(self, "responses")
        self.chat = SimpleNamespace(completions=FakeEndpoint(self, "chat.completions"))


def openai_provider(*replies: Reply, key=KEY) -> tuple[OpenAIResponsesProvider, FakeClient]:
    client = FakeClient(*replies)
    return OpenAIResponsesProvider(MODEL, key, client=client), client


def compat_provider(
    *replies: Reply, name="openrouter", key=KEY, base_url=OPENROUTER_BASE_URL
) -> tuple[OpenAICompatProvider, FakeClient]:
    client = FakeClient(*replies)
    return OpenAICompatProvider(name, MODEL, key, base_url=base_url, client=client), client


# Responses API events, as the SDK parses them.

_EVENT = TypeAdapter(ResponseStreamEvent)


def event(**data):
    return _EVENT.validate_python({"sequence_number": 1, **data})


def text_delta(text):
    return event(
        type="response.output_text.delta",
        delta=text,
        item_id="msg_1",
        output_index=0,
        content_index=0,
        logprobs=[],
    )


def output_text(text, *annotations):
    return {"type": "output_text", "text": text, "annotations": list(annotations)}


def url_citation(url, title):
    return {"type": "url_citation", "url": url, "title": title, "start_index": 0, "end_index": 1}


def message(*parts):
    return {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "status": "completed",
        "content": list(parts),
    }


def web_search_call(action="search"):
    actions = {
        "search": {"type": "search", "query": "q"},
        "open_page": {"type": "open_page", "url": "https://a.example"},
    }
    return {
        "type": "web_search_call",
        "id": "ws_1",
        "status": "completed",
        "action": actions[action],
    }


def response_data(*output, status="completed", usage=(10, 5), tool_usage=None, **extra):
    data = {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "model": MODEL,
        "output": list(output),
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "status": status,
        **extra,
    }
    if usage is not None:
        data["usage"] = {
            "input_tokens": usage[0],
            "output_tokens": usage[1],
            "total_tokens": sum(usage),
            "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        }
    if tool_usage is not None:
        no_images = {
            "input_tokens": 0,
            "input_tokens_details": {"image_tokens": 0, "text_tokens": 0},
            "output_tokens": 0,
            "total_tokens": 0,
        }
        data["tool_usage"] = {"image_gen": no_images, "web_search": {"num_requests": tool_usage}}
    return data


def finished(*output, kind="response.completed", **kw):
    """The event that ends a reply: completed, incomplete or failed."""
    return event(type=kind, response=response_data(*output, **kw))


# Chat Completions chunks, as the SDK parses them.


def chunk(*choices, usage=None, lenient=False, **extra):
    data = {
        "id": "gen-1",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": MODEL,
        "choices": list(choices),
        **extra,
    }
    if usage is not None:
        data["usage"] = usage
    # The SDK builds chunks without validating them; a value outside the SDK's Literal
    # (OpenRouter's finish_reason "error") needs the same leniency here.
    if lenient:
        return ChatCompletionChunk.construct(**data)
    return ChatCompletionChunk.model_validate(data)


def choice(content=None, *, finish_reason=None, **delta):
    if content is not None:
        delta["content"] = content
    return {"index": 0, "delta": delta, "finish_reason": finish_reason}


def chat_usage(prompt, completion, *, web_searches=None):
    usage = {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
    }
    if web_searches is not None:
        usage["server_tool_use_details"] = {"web_search_requests": web_searches}
    return usage


def nested_citation(url, title):
    """OpenRouter's documented shape: the fields under `url_citation`."""
    return {
        "type": "url_citation",
        "url_citation": {"url": url, "title": title, "start_index": 0, "end_index": 1},
    }


def flat_citation(url, title):
    return {"type": "url_citation", "url": url, "title": title}


# Errors, as the SDK raises them.


def request_for(url="https://api.openai.com/v1/responses"):
    return httpx2.Request("POST", url)


def status_error(cls, status, message, body=None):
    return cls(message, response=httpx2.Response(status, request=request_for()), body=body)


def stream_error(code, message):
    """An error object inside a stream (HTTP 200): the SDK raises the general APIError."""
    return openai.APIError(message, request_for(), body={"code": code, "message": message})


def assert_hides_provider_text(error: BaseException) -> None:
    """Nothing the SDK said rides along in a chained exception."""
    assert error.__cause__ is None and error.__suppress_context__


# --- build_responses_params ----------------------------------------------------------------


def test_responses_params_for_text():
    p = build_responses_params(MODEL, req("hi"))
    assert p == {
        "model": MODEL,
        "instructions": "You are a tutor.",
        "input": [{"role": "user", "content": "hi"}],
        "max_output_tokens": 4096,
        "store": False,
        "stream": True,
    }


def test_responses_params_keep_earlier_messages_in_order():
    history = (Message("user", "first"), Message("assistant", "reply"))
    p = build_responses_params(MODEL, req("now", history=history, max_tokens=16))
    assert p["input"] == [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "now"},
    ]
    assert p["max_output_tokens"] == 16


def test_responses_params_with_attachments_and_web_search(sample_pdf, sample_png):
    img, pdf = Attachment.from_path(sample_png), Attachment.from_path(sample_pdf)
    p = build_responses_params(MODEL, req("x", attachments=(img, pdf), web=True))
    assert p["input"][-1]["content"] == [
        {"type": "input_image", "image_url": data_url(sample_png, "image/png"), "detail": "auto"},
        {
            "type": "input_file",
            "filename": "sample.pdf",
            "file_data": data_url(sample_pdf, "application/pdf"),
        },
        {"type": "input_text", "text": "x"},
    ]
    assert p["tools"] == [{"type": "web_search"}]


def test_responses_params_put_attachments_on_the_last_user_message(sample_png):
    request = AIRequest(
        system="s",
        messages=(Message("user", "look"), Message("assistant", "ok")),
        attachments=(Attachment.from_path(sample_png),),
    )
    p = build_responses_params(MODEL, request)
    assert [part["type"] for part in p["input"][0]["content"]] == ["input_image", "input_text"]
    assert p["input"][1] == {"role": "assistant", "content": "ok"}


# --- build_chat_params ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "usage_option"),
    [
        ("openrouter", {}),  # OpenRouter sends usage unasked; stream_options are deprecated there
        ("litellm", {"stream_options": {"include_usage": True}}),  # OpenAI's way to ask for it
    ],
)
def test_chat_params_for_text(name, usage_option):
    p = build_chat_params(name, MODEL, req("hi", max_tokens=16))
    assert p == {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "You are a tutor."},
            {"role": "user", "content": "hi"},
        ],
        "max_completion_tokens": 16,
        "stream": True,
        **usage_option,
    }


def test_chat_params_keep_earlier_messages_in_order():
    history = (Message("user", "first"), Message("assistant", "reply"))
    p = build_chat_params("openrouter", MODEL, req("now", history=history))
    assert p["messages"][1:] == [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "now"},
    ]


def test_openrouter_params_with_attachments_and_web_search(sample_pdf, sample_png):
    img, pdf = Attachment.from_path(sample_png), Attachment.from_path(sample_pdf)
    p = build_chat_params("openrouter", MODEL, req("x", attachments=(img, pdf), web=True))
    assert p["messages"][-1]["content"] == [
        {"type": "image_url", "image_url": {"url": data_url(sample_png, "image/png")}},
        {
            "type": "file",
            "file": {
                "filename": "sample.pdf",
                "file_data": data_url(sample_pdf, "application/pdf"),
            },
        },
        {"type": "text", "text": "x"},
    ]
    assert p["tools"] == [OPENROUTER_WEB_SEARCH]
    assert "plugins" not in p  # OpenRouter's default PDF handling: the model's own, or OCR


def test_litellm_sends_images_but_never_web_search(sample_png):
    img = Attachment.from_path(sample_png)
    p = build_chat_params("litellm", MODEL, req("x", attachments=(img,), web=True))
    assert p["messages"][-1]["content"] == [
        {"type": "image_url", "image_url": {"url": data_url(sample_png, "image/png")}},
        {"type": "text", "text": "x"},
    ]
    assert "tools" not in p


def test_chat_params_put_attachments_on_the_last_user_message(sample_png):
    request = AIRequest(
        system="s",
        messages=(Message("user", "look"), Message("assistant", "ok")),
        attachments=(Attachment.from_path(sample_png),),
    )
    p = build_chat_params("openrouter", MODEL, request)
    assert [part["type"] for part in p["messages"][1]["content"]] == ["image_url", "text"]
    assert p["messages"][2] == {"role": "assistant", "content": "ok"}


# --- The providers -------------------------------------------------------------------------


def test_openai_name_model_and_capabilities():
    p, _ = openai_provider()
    assert p.name == "openai" and p.model == MODEL
    assert p.capabilities() == Capabilities(images=True, pdf=True, web_search=True)


@pytest.mark.parametrize(
    ("name", "caps"),
    [
        ("openrouter", Capabilities(images=None, pdf=True, web_search=True)),
        ("litellm", Capabilities(images=None, pdf=False, web_search=False)),
    ],
)
def test_compat_name_model_and_capabilities(name, caps):
    p, _ = compat_provider(name=name, base_url=PROXY)
    assert p.name == name and p.model == MODEL
    assert p.capabilities() == caps


def test_each_provider_builds_its_sdk_client_with_the_key_and_base_url(monkeypatch):
    built = []
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: built.append(kw) or FakeClient())
    OpenAIResponsesProvider(MODEL, KEY)
    OpenAICompatProvider("openrouter", MODEL, KEY, base_url=OPENROUTER_BASE_URL)
    OpenAICompatProvider("litellm", MODEL, KEY, base_url=PROXY)
    # The Authorization so the SDK drops one from the environment; the `omit`s so it leaves out
    # what this machine runs.
    headers = {"Authorization": f"Bearer {KEY}", **NO_SYSTEM_INFO}
    assert built == [
        {"api_key": KEY, "base_url": "https://api.openai.com/v1", "default_headers": headers},
        {"api_key": KEY, "base_url": "https://openrouter.ai/api/v1", "default_headers": headers},
        {"api_key": KEY, "base_url": PROXY, "default_headers": headers},
    ]


PROXY_VARIABLES = ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY")


@pytest.fixture
def environment_proxy(monkeypatch):
    """A proxy for every request, as some corporate laptops and VPN tools set, and nothing
    in NO_PROXY: httpx2 has no localhost bypass of its own."""
    for name in PROXY_VARIABLES:
        monkeypatch.setenv(name, "http://proxy.example.invalid:3128")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    "base_url",
    [
        "http://localhost:4000/v1",
        "http://127.0.0.1:4000/v1",
        "http://[::1]:4000/v1",
        "https://localhost:4443/v1",
    ],
)
def test_a_proxy_on_this_machine_is_reached_directly_whatever_http_proxy_says(
    environment_proxy, base_url
):
    # Plain http to this machine carries the key, the exercise and the learner's code in
    # clear text: an HTTP proxy from the environment must never be on the way.
    http = OpenAICompatProvider("litellm", MODEL, KEY, base_url=base_url)._client._client

    assert http._transport_for_url(httpx2.URL(f"{base_url}/chat/completions")) is http._transport
    assert not http.trust_env


@pytest.mark.parametrize(
    ("build", "url"),
    [
        (lambda: OpenAIResponsesProvider(MODEL, KEY), "https://api.openai.com/v1/responses"),
        (
            lambda: OpenAICompatProvider("openrouter", MODEL, KEY, base_url=OPENROUTER_BASE_URL),
            "https://openrouter.ai/api/v1/chat/completions",
        ),
        (
            lambda: OpenAICompatProvider("litellm", MODEL, KEY, base_url=PROXY),
            "https://proxy.example:4000/v1/chat/completions",
        ),
    ],
    ids=["openai", "openrouter", "litellm"],
)
def test_an_https_host_elsewhere_still_follows_the_environments_proxy(
    environment_proxy, build, url
):
    # Over HTTPS the proxy sees only the host it is asked to connect to, and some networks
    # can reach the provider no other way.
    http = build()._client._client

    assert http._transport_for_url(httpx2.URL(url)) is not http._transport
    assert http.trust_env


@pytest.fixture
def environment_headers(monkeypatch):
    """What the openai SDK reads from the environment and would add to every request, whatever
    the host."""
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "Authorization: Bearer ENVTOKEN\nX-Extra: 1")
    monkeypatch.setenv("OPENAI_ORG_ID", "org-from-env")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-from-env")
    monkeypatch.setenv("OPENAI_ADMIN_KEY", "admin-from-env-" + "a" * 20)
    monkeypatch.setenv("OPENAI_BASE_URL", "http://elsewhere.example/v1")


def test_the_sdk_keeps_environment_headers_where_the_adapters_drop_them(environment_headers):
    # The adapters drop the environment's headers through the SDK's private _custom_headers,
    # as no public option does it. An SDK that moves them fails here first.
    client = openai.OpenAI(api_key=KEY, base_url=OPENROUTER_BASE_URL)
    assert client._custom_headers == {"Authorization": "Bearer ENVTOKEN", "X-Extra": "1"}
    adapter = OpenAICompatProvider("openrouter", MODEL, KEY, base_url=OPENROUTER_BASE_URL)
    assert adapter._client._custom_headers == {"Authorization": f"Bearer {KEY}", **NO_SYSTEM_INFO}


def _mock_reply(name: str) -> str:
    if name == "openai":
        final = finished(message(output_text("OK")))
        return sse(final.model_dump(mode="json", exclude_none=True), named=True)
    done = chunk(choice("OK", finish_reason="stop"), usage=chat_usage(3, 1))
    return sse(done.model_dump(mode="json", exclude_none=True), named=False) + "data: [DONE]\n\n"


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("openai", "https://api.openai.com/v1/responses"),
        ("openrouter", "https://openrouter.ai/api/v1/chat/completions"),
        ("litellm", "https://proxy.example:4000/v1/chat/completions"),
        ("litellm", "http://localhost:4000/v1/chat/completions"),
    ],
)
def test_only_the_learners_key_goes_out_whatever_the_environment_adds(
    monkeypatch, environment_headers, name, url
):
    # The SDK's own client, built by the adapter, over a mock transport.
    sent = []
    reply = _mock_reply(name)

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, text=reply, headers={"content-type": "text/event-stream"})

    http = httpx2.Client(transport=httpx2.MockTransport(handle))
    sdk_client = openai.OpenAI
    monkeypatch.setattr(
        openai, "OpenAI", lambda **kw: sdk_client(**{**kw, "http_client": http}, max_retries=0)
    )
    if name == "openai":
        provider = OpenAIResponsesProvider(MODEL, KEY)
    else:
        base_url = url.removesuffix("/chat/completions")
        provider = OpenAICompatProvider(name, MODEL, KEY, base_url=base_url)

    assert complete(provider, req("ping")).text == "OK"

    (request,) = sent
    assert str(request.url) == url
    assert request.headers.get_list("authorization") == [f"Bearer {KEY}"]
    names = {header.lower() for header in request.headers}
    assert names.isdisjoint({"x-extra", "openai-organization", "openai-project"})
    values = " ".join(request.headers.values())
    assert "ENVTOKEN" not in values and "from-env" not in values


SYSTEM_INFO = ("x-stainless-os", "x-stainless-arch", "x-stainless-runtime")
SYSTEM_INFO += ("x-stainless-runtime-version",)


def _recording_http(name: str, sent: list) -> httpx2.Client:
    reply = _mock_reply(name)

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, text=reply, headers={"content-type": "text/event-stream"})

    return httpx2.Client(transport=httpx2.MockTransport(handle))


def test_the_sdk_on_its_own_sends_this_machines_os_cpu_and_python():
    # What the adapters' clients leave out, below: a new SDK that stops sending them, or
    # renames them, fails here first.
    sent = []
    client = openai.OpenAI(api_key=KEY, http_client=_recording_http("openai", sent), max_retries=0)
    complete(OpenAIResponsesProvider(MODEL, KEY, client=client), req("ping"))
    (request,) = sent
    assert all(request.headers.get(name) for name in SYSTEM_INFO)


@pytest.mark.parametrize(
    ("name", "base_url"),
    [
        ("openai", None),
        ("openrouter", OPENROUTER_BASE_URL),
        ("litellm", PROXY),
        ("litellm", "http://localhost:4000/v1"),
    ],
)
def test_no_request_says_which_os_cpu_or_python_this_machine_has(monkeypatch, name, base_url):
    """The SDK's client, built by the adapter, sends the request without them."""
    sent = []
    http = _recording_http(name, sent)
    sdk_client = openai.OpenAI
    monkeypatch.setattr(
        openai, "OpenAI", lambda **kw: sdk_client(**{**kw, "http_client": http}, max_retries=0)
    )
    if name == "openai":
        provider = OpenAIResponsesProvider(MODEL, KEY)
    else:
        provider = OpenAICompatProvider(name, MODEL, KEY, base_url=base_url)

    assert complete(provider, req("ping")).text == "OK"

    (request,) = sent
    names = {header.lower() for header in request.headers}
    assert names.isdisjoint(SYSTEM_INFO)
    assert request.headers["x-stainless-lang"] == "python"  # the SDK's other headers stay
    assert request.headers.get_list("authorization") == [f"Bearer {KEY}"]


@pytest.mark.parametrize(
    ("build", "where"),
    [
        (lambda: OpenAIResponsesProvider(MODEL, KEY), ("https", "api.openai.com", "/v1/")),
        (
            lambda: OpenAICompatProvider("openrouter", MODEL, KEY, base_url=OPENROUTER_BASE_URL),
            ("https", "openrouter.ai", "/api/v1/"),
        ),
        (
            lambda: OpenAICompatProvider("litellm", MODEL, KEY, base_url=PROXY),
            ("https", "proxy.example", "/v1/"),
        ),
    ],
    ids=["openai", "openrouter", "litellm"],
)
def test_the_key_goes_only_to_the_chosen_host_whatever_openai_base_url_says(
    monkeypatch, build, where
):
    # With no base_url the SDK follows OPENAI_BASE_URL. Building the client makes
    # no network call.
    monkeypatch.setenv("OPENAI_BASE_URL", "http://elsewhere.example/v1")
    base_url = build()._client.base_url
    assert (base_url.scheme, base_url.host, base_url.path) == where


# --- Streaming through the Responses API ---------------------------------------------------


def test_responses_stream_yields_text_then_done_with_citations():
    final = finished(
        {"type": "reasoning", "id": "rs_1", "summary": []},
        web_search_call(),
        message(
            output_text(
                "Lists are mutable.",
                url_citation("https://a.example", "A"),
                {"type": "file_citation", "file_id": "f", "filename": "f.txt", "index": 0},
                url_citation("https://b.example", ""),
                url_citation("https://a.example", "A again"),
            )
        ),
        usage=(120, 30),
        tool_usage=2,
    )
    items = [event(type="response.created", response=response_data(status="in_progress"))]
    items += [text_delta("Lists are "), text_delta("mutable."), final]
    p, client = openai_provider(Reply(items))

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
    assert endpoint == "responses"
    assert kw == build_responses_params(MODEL, req("Are lists mutable?", web=True))
    assert client.streams[0].closed


def test_without_tool_usage_web_searches_are_counted_from_the_search_calls():
    final = finished(
        web_search_call(),
        web_search_call("open_page"),  # reading a page isn't a search
        web_search_call(),
        message(output_text("Found.")),
    )
    p, _ = openai_provider(Reply([text_delta("Found."), final]))
    assert complete(p, req("q", web=True)).usage == Usage(10, 5, web_searches=2)


def test_a_reply_cut_short_by_the_token_limit_is_not_an_error():
    # The setup test call asks for 16 tokens; a reasoning model can spend them all thinking.
    final = finished(
        {"type": "reasoning", "id": "rs_1", "summary": []},
        kind="response.incomplete",
        status="incomplete",
        incomplete_details={"reason": "max_output_tokens"},
    )
    p, _ = openai_provider(Reply([final]))
    assert list(p.stream(req("ping", max_tokens=16))) == [
        Done(AIResponse("", usage=Usage(10, 5), truncated=True))
    ]


def test_a_responses_reply_cut_off_at_the_limit_keeps_its_text_and_says_so():
    final = finished(
        message(output_text("Step 1. Sort")),
        kind="response.incomplete",
        status="incomplete",
        incomplete_details={"reason": "max_output_tokens"},
    )
    p, _ = openai_provider(Reply([text_delta("Step 1. Sort"), final]))
    response = complete(p, req("walk me through it"))
    assert (response.text, response.truncated) == ("Step 1. Sort", True)

    p, _ = openai_provider(Reply([finished(message(output_text("Done.")))]))
    assert complete(p, req("x")).truncated is False


def test_responses_refusal_raises_ai_error():
    final = finished(message({"type": "refusal", "refusal": "I can't help with that."}))
    p, client = openai_provider(Reply([final]))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "The model declined this request."
    assert client.streams[0].closed


def test_a_responses_reply_stopped_by_the_content_filter_is_declined():
    final = finished(
        message(output_text("Here is how to")),
        kind="response.incomplete",
        status="incomplete",
        incomplete_details={"reason": "content_filter"},
    )
    p, client = openai_provider(Reply([text_delta("Here is how to"), final]))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "The model declined this request."
    assert client.streams[0].closed


def test_a_stream_that_stops_before_the_reply_ends_is_an_error():
    p, client = openai_provider(Reply([text_delta("Half a")]))
    with pytest.raises(AIError, match="The model's reply ended early."):
        list(p.stream(req("x")))
    assert client.streams[0].closed


@pytest.mark.parametrize(
    "failure",
    [
        lambda message: event(type="error", code="server_error", message=message),
        lambda message: finished(
            kind="response.failed",
            status="failed",
            error={"code": "server_error", "message": message},
        ),
    ],
    ids=["error-event", "response-failed"],
)
def test_a_failure_inside_the_responses_stream_keeps_its_message_redacted(failure):
    p, client = openai_provider(Reply([text_delta("partial"), failure(f"Oops {KEY}")]))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == f"Oops {REDACTED}"
    assert client.streams[0].closed


@pytest.mark.parametrize(
    "failure",
    [
        event(type="error", code="rate_limit_exceeded", message="slow down"),
        finished(
            kind="response.failed",
            status="failed",
            error={"code": "rate_limit_exceeded", "message": "slow down"},
        ),
    ],
    ids=["error-event", "response-failed"],
)
def test_a_rate_limit_inside_the_responses_stream_is_mapped(failure):
    p, _ = openai_provider(Reply([failure]))
    with pytest.raises(RateLimitError, match="OpenAI is rate-limiting requests"):
        list(p.stream(req("x")))


def test_a_failed_response_without_an_error_is_still_an_error():
    p, _ = openai_provider(Reply([finished(kind="response.failed", status="failed")]))
    with pytest.raises(AIError, match="The model's reply ended early."):
        list(p.stream(req("x")))


def test_closing_the_responses_stream_early_closes_the_http_stream():
    final = finished(message(output_text("abc")))
    p, client = openai_provider(Reply([text_delta("a"), text_delta("b"), text_delta("c"), final]))
    events = p.stream(req("x"))
    assert next(events) == TextDelta("a")
    assert not client.streams[0].closed
    events.close()
    assert client.streams[0].closed


# --- Streaming through Chat Completions ----------------------------------------------------


def test_chat_stream_yields_text_then_done_with_usage():
    # OpenRouter's usage chunk repeats the finish_reason in its one choice: not a second end.
    items = [
        chunk(choice("", role="assistant")),
        chunk(choice("Lists are ")),
        chunk(choice("mutable.", finish_reason="stop")),
        chunk(
            choice("", finish_reason="stop"),
            usage=chat_usage(120, 30, web_searches=2),
        ),
    ]
    p, client = compat_provider(Reply(items))

    events = list(p.stream(req("Are lists mutable?", web=True)))

    assert events == [
        TextDelta("Lists are "),
        TextDelta("mutable."),
        Done(
            AIResponse(
                "Lists are mutable.",
                usage=Usage(input_tokens=120, output_tokens=30, web_searches=2),
            )
        ),
    ]
    endpoint, kw = client.calls[0]
    assert endpoint == "chat.completions"
    assert kw == build_chat_params("openrouter", MODEL, req("Are lists mutable?", web=True))
    assert client.streams[0].closed


@pytest.mark.parametrize(
    ("details", "searches"),
    [
        ({"server_tool_use_details": {"web_search_requests": 3}}, 3),  # OpenRouter's docs
        ({"server_tool_use": {"web_search_requests": 2}}, 2),  # Anthropic's shape
        ({"server_tool_use_details": {"web_search_requests": None}}, 0),
        ({"server_tool_use_details": {}}, 0),
        ({"server_tool_use_details": None}, 0),
    ],
)
def test_chat_usage_counts_web_searches_in_either_shape(details, searches):
    usage = chat_usage(50, 9) | details
    items = [chunk(choice("hi", finish_reason="stop")), chunk(usage=usage)]
    p, _ = compat_provider(Reply(items))
    assert complete(p, req("x", web=True)).usage == Usage(50, 9, web_searches=searches)


def test_chat_usage_without_web_search_details_counts_no_searches():
    # With include_usage, OpenAI's last chunk carries the usage and no choices.
    items = [chunk(choice("hi", finish_reason="stop")), chunk(usage=chat_usage(7, 1))]
    p, _ = compat_provider(Reply(items), name="litellm", base_url=PROXY)
    assert complete(p, req("x")) == AIResponse("hi", usage=Usage(7, 1, web_searches=0))


def test_chat_citations_are_read_from_the_deltas_and_any_message():
    items = [
        chunk(choice("See ", annotations=[nested_citation("https://a.example", "A")])),
        chunk(
            choice(
                "these.",
                annotations=[
                    flat_citation("https://b.example", "B"),
                    {"type": "file_annotation", "file": {"name": "x"}},
                ],
            )
        ),
        chunk(
            {
                "index": 0,
                "delta": {},
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "annotations": [
                        nested_citation("https://a.example", "A again"),
                        nested_citation("https://c.example", ""),
                    ],
                },
            }
        ),
    ]
    p, _ = compat_provider(Reply(items))
    assert complete(p, req("x", web=True)).citations == (
        Citation("https://a.example", "A"),
        Citation("https://b.example", "B"),
        Citation("https://c.example"),
    )


def test_a_chat_reply_cut_short_by_the_token_limit_is_not_an_error():
    items = [chunk(choice("", finish_reason="length"), usage=chat_usage(8, 16))]
    p, _ = compat_provider(Reply(items))
    assert list(p.stream(req("ping", max_tokens=16))) == [
        Done(AIResponse("", usage=Usage(8, 16), truncated=True))
    ]


@pytest.mark.parametrize("name", ["openrouter", "litellm"])
def test_a_chat_reply_cut_off_at_the_limit_keeps_its_text_and_says_so(name):
    items = [chunk(choice("Step 1. ")), chunk(choice("Sort", finish_reason="length"))]
    p, _ = compat_provider(Reply(items), name=name, base_url=PROXY)
    response = complete(p, req("walk me through it"))
    assert (response.text, response.truncated) == ("Step 1. Sort", True)

    p, _ = compat_provider(Reply([chunk(choice("Done.", finish_reason="stop"))]))
    assert complete(p, req("x")).truncated is False


def test_chat_refusal_raises_ai_error():
    items = [chunk(choice(refusal="I can't help with that.", finish_reason="stop"))]
    p, client = compat_provider(Reply(items))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "The model declined this request."
    assert client.streams[0].closed


@pytest.mark.parametrize("name", ["openrouter", "litellm"])
def test_a_chat_reply_stopped_by_the_content_filter_is_declined(name):
    items = [chunk(choice("Here is how to")), chunk(choice("", finish_reason="content_filter"))]
    p, client = compat_provider(Reply(items), name=name, base_url=PROXY)
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "The model declined this request."
    assert client.streams[0].closed


def test_a_chat_stream_that_finishes_with_an_error_is_an_error():
    # OpenRouter's mid-stream error carries an error object too (the SDK raises on it); a
    # finish_reason of "error" alone still isn't a finished reply.
    items = [chunk(choice("Hel")), chunk(choice("", finish_reason="error"), lenient=True)]
    p, client = compat_provider(Reply(items))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "OpenRouter stopped the reply with an error."
    assert client.streams[0].closed


def test_closing_the_chat_stream_early_closes_the_http_stream():
    items = [chunk(choice("a")), chunk(choice("b")), chunk(choice("c", finish_reason="stop"))]
    p, client = compat_provider(Reply(items))
    events = p.stream(req("x"))
    assert next(events) == TextDelta("a")
    assert not client.streams[0].closed
    events.close()
    assert client.streams[0].closed


# --- Errors --------------------------------------------------------------------------------

PROVIDERS = ["openai", "openrouter", "litellm"]
# How the errors name each provider: never "(untested)", which is setup's alone.
LABELS = {"openai": "OpenAI", "openrouter": "OpenRouter", "litellm": "LiteLLM proxy"}


def provider_for(name, *replies: Reply, key=KEY):
    if name == "openai":
        return openai_provider(*replies, key=key)
    base_url = PROXY if name == "litellm" else OPENROUTER_BASE_URL
    return compat_provider(*replies, name=name, key=key, base_url=base_url)


@pytest.mark.parametrize("name", PROVIDERS)
def test_auth_error_is_mapped_and_redacted(name):
    sdk_error = status_error(openai.AuthenticationError, 401, f"Error code: 401 - bad key {KEY}")
    p, _ = provider_for(name, Reply(error=sdk_error))
    with pytest.raises(AuthError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == f"{LABELS[name]} rejected the key."
    assert error.value.hint == "Run `practice setup`."
    assert KEY not in repr(error.value.args)
    assert_hides_provider_text(error.value)


@pytest.mark.parametrize("name", PROVIDERS)
def test_rate_limit_is_mapped(name):
    sdk_error = status_error(openai.RateLimitError, 429, "Error code: 429 - slow down")
    p, _ = provider_for(name, Reply(error=sdk_error))
    with pytest.raises(RateLimitError) as error:
        list(p.stream(req("x")))
    label = LABELS[name]
    assert str(error.value) == f"{label} is rate-limiting requests; try again in a minute."
    assert_hides_provider_text(error.value)


def test_an_openai_quota_that_is_spent_is_not_called_a_rate_limit():
    body = {"code": "insufficient_quota", "message": "You exceeded your current quota."}
    message = "Error code: 429 - You exceeded your current quota."
    p, _ = openai_provider(Reply(error=status_error(openai.RateLimitError, 429, message, body)))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == message


@pytest.mark.parametrize("cls", ["APIConnectionError", "APITimeoutError"])
@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("openai", "Couldn't reach OpenAI."),
        ("openrouter", "Couldn't reach OpenRouter."),
        ("litellm", "Couldn't reach LiteLLM proxy at proxy.example:4000."),
    ],
)
def test_connection_failure_is_mapped(cls, name, message):
    p, _ = provider_for(name, Reply(error=getattr(openai, cls)(request=request_for())))
    with pytest.raises(ConnectionFailed) as error:
        list(p.stream(req("x")))
    assert str(error.value) == message
    assert_hides_provider_text(error.value)


def test_a_litellm_connection_failure_names_only_the_host():
    base_url = "https://someone:pw@proxy.example:4000/v1?api_key=hidden"
    p, _ = compat_provider(
        Reply(error=openai.APIConnectionError(request=request_for())),
        name="litellm",
        base_url=base_url,
    )
    with pytest.raises(ConnectionFailed) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Couldn't reach LiteLLM proxy at proxy.example:4000."


@pytest.mark.parametrize("mid_stream", [False, True], ids=["status", "mid-stream"])
@pytest.mark.parametrize(
    ("status", "expected", "message", "hint"),
    [
        (401, AuthError, "OpenRouter rejected the key.", "Run `practice setup`."),
        (
            402,
            AIError,
            "Your OpenRouter account is out of credits.",
            "Add credits at openrouter.ai, then try again.",
        ),
        (403, AIError, f"Key limit exceeded {REDACTED}", None),
        (
            429,
            RateLimitError,
            "OpenRouter is rate-limiting requests; try again in a minute.",
            None,
        ),
    ],
)
def test_openrouter_errors_are_mapped_by_status(mid_stream, status, expected, message, hint):
    # In a stream, the error arrives as HTTP 200 with the status as its code.
    text = f"Key limit exceeded {KEY}"
    body = {"code": status, "message": text}
    if mid_stream:
        reply = Reply([chunk(choice("partial"))], error_mid_stream=stream_error(status, text))
    else:
        reply = Reply(error=status_error(openai.APIStatusError, status, text, body))
    p, client = compat_provider(reply)
    with pytest.raises(expected) as error:
        list(p.stream(req("x")))
    assert type(error.value) is expected
    assert str(error.value) == message
    assert error.value.hint == hint
    assert_hides_provider_text(error.value)
    if mid_stream:
        assert client.streams[0].closed


@pytest.mark.parametrize("name", PROVIDERS)
def test_other_api_errors_keep_their_message_redacted(name):
    sdk_error = status_error(openai.BadRequestError, 400, f"Error code: 400 - bad {KEY}")
    p, _ = provider_for(name, Reply(error=sdk_error))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == f"Error code: 400 - bad {REDACTED}"
    assert_hides_provider_text(error.value)


@pytest.mark.parametrize("name", PROVIDERS)
def test_the_key_is_redacted_whatever_its_shape(name):
    odd_key = "plain" + "x" * 20  # not shaped like any provider's key
    sdk_error = status_error(openai.InternalServerError, 500, f"Error code: 500 - {odd_key}")
    p, _ = provider_for(name, Reply(error=sdk_error), key=odd_key)
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == f"Error code: 500 - {REDACTED}"


@pytest.mark.parametrize("name", PROVIDERS)
def test_an_sdk_error_that_isnt_from_the_api_is_redacted_too(name):
    p, _ = provider_for(name, Reply(error=openai.OpenAIError(f"Bad client setup {KEY}")))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == f"Bad client setup {REDACTED}"
    assert_hides_provider_text(error.value)


_STATUS_ERRORS = {
    400: openai.BadRequestError,
    404: openai.NotFoundError,
    422: openai.UnprocessableEntityError,
}


@pytest.mark.parametrize(
    ("name", "status", "message"),
    [
        ("litellm", 400, "The model behind your LiteLLM proxy didn't accept the image."),
        ("litellm", 422, "The model behind your LiteLLM proxy didn't accept the image."),
        ("openrouter", 400, "The model you chose on OpenRouter didn't accept the image."),
        ("openrouter", 404, "The model you chose on OpenRouter didn't accept the image."),
        ("openrouter", 422, "The model you chose on OpenRouter didn't accept the image."),
    ],
)
def test_a_model_that_refuses_the_image_is_a_capability_error(sample_png, name, status, message):
    # Where images are unknown, the request itself is the probe; nothing
    # is cached.
    error_text = f"Error code: {status} - no vision {KEY}"
    p, _ = provider_for(name, Reply(error=status_error(_STATUS_ERRORS[status], status, error_text)))
    with pytest.raises(CapabilityError) as error:
        list(p.stream(req("x", attachments=(Attachment.from_path(sample_png),))))
    # The provider's own words follow, redacted: the cause may be another, such as a context
    # that is too long.
    label = {"litellm": "LiteLLM proxy", "openrouter": "OpenRouter"}[name]
    said = f"Error code: {status} - no vision {REDACTED}"
    assert str(error.value) == f"{message} {label} said: {said}"
    assert error.value.hint == (
        "Choose a vision-capable model with `practice setup`, or paste the text instead."
    )
    assert_hides_provider_text(error.value)


@pytest.mark.parametrize(
    ("name", "with_image", "status"),
    [
        ("litellm", False, 400),
        ("openrouter", False, 404),
        ("litellm", True, 404),  # a proxy's 404 is a wrong model or route, not an image
        ("openai", True, 400),  # OpenAI's models all read images
    ],
    ids=["litellm-no-image", "openrouter-no-image", "litellm-404", "openai-image"],
)
def test_other_bad_requests_are_not_called_an_image_problem(sample_png, name, with_image, status):
    attachments = (Attachment.from_path(sample_png),) if with_image else ()
    text = f"Error code: {status} - bad model"
    p, _ = provider_for(name, Reply(error=status_error(_STATUS_ERRORS[status], status, text)))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x", attachments=attachments)))
    assert type(error.value) is AIError
    assert str(error.value) == text


# --- The real SDK, over a mock transport ---------------------------------------------------


def sse(*events: dict, named: bool) -> str:
    """Server-sent events: the Responses API names each one; Chat Completions doesn't."""
    lines = ""
    for data in events:
        if named:
            lines += f"event: {data['type']}\n"
        lines += f"data: {json.dumps(data)}\n\n"
    return lines


def real_client(base_url: str, reply: str, sent: list) -> openai.OpenAI:
    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, text=reply, headers={"content-type": "text/event-stream"})

    http = httpx2.Client(transport=httpx2.MockTransport(handle))
    return openai.OpenAI(api_key=KEY, base_url=base_url, http_client=http, max_retries=0)


def test_the_real_sdk_takes_the_responses_params_and_streams_the_reply(sample_pdf, sample_png):
    # The fakes above take any keyword; this checks the installed SDK knows them all.
    delta = text_delta("O").model_dump(mode="json")
    final = finished(message(output_text("OK", url_citation("https://a.example", "A"))))
    reply = sse(
        {**delta, "delta": "O"},
        {**delta, "delta": "K"},
        final.model_dump(mode="json", exclude_none=True),
        named=True,
    )
    sent = []
    client = real_client("https://api.openai.com/v1", reply, sent)
    attachments = (Attachment.from_path(sample_png), Attachment.from_path(sample_pdf))
    request = req("ping", attachments=attachments, web=True)

    events = list(OpenAIResponsesProvider(MODEL, KEY, client=client).stream(request))

    assert events == [
        TextDelta("O"),
        TextDelta("K"),
        Done(AIResponse("OK", (Citation("https://a.example", "A"),), usage=Usage(10, 5))),
    ]
    (sent_request,) = sent
    assert str(sent_request.url) == "https://api.openai.com/v1/responses"
    assert json.loads(sent_request.content) == build_responses_params(MODEL, request)


def test_the_real_sdk_takes_the_chat_params_and_streams_the_reply(sample_pdf, sample_png):
    # The SDK takes OpenRouter's server tool as it is, so no extra_body is needed. The keep-
    # alive comment is the SDK's to skip.
    chunks = [
        chunk(choice("O", role="assistant")),
        chunk(choice("K", annotations=[nested_citation("https://a.example", "A")])),
        chunk(choice("", finish_reason="stop"), usage=chat_usage(10, 2, web_searches=1)),
    ]
    reply = ": OPENROUTER PROCESSING\n\n" + sse(
        *(c.model_dump(mode="json", exclude_none=True) for c in chunks), named=False
    )
    sent = []
    client = real_client(OPENROUTER_BASE_URL, reply + "data: [DONE]\n\n", sent)
    attachments = (Attachment.from_path(sample_png), Attachment.from_path(sample_pdf))
    request = req("ping", attachments=attachments, web=True)
    p = OpenAICompatProvider("openrouter", MODEL, KEY, base_url=OPENROUTER_BASE_URL, client=client)

    events = list(p.stream(request))

    assert events == [
        TextDelta("O"),
        TextDelta("K"),
        Done(AIResponse("OK", (Citation("https://a.example", "A"),), usage=Usage(10, 2, 1))),
    ]
    (sent_request,) = sent
    assert str(sent_request.url) == "https://openrouter.ai/api/v1/chat/completions"
    body = json.loads(sent_request.content)
    assert body == build_chat_params("openrouter", MODEL, request)
    assert body["tools"] == [OPENROUTER_WEB_SEARCH]


def test_the_real_sdk_raises_openrouters_mid_stream_error_and_it_is_mapped():
    error_chunk = {
        **chunk(choice("")).model_dump(mode="json", exclude_none=True),
        "error": {"code": 402, "message": f"Insufficient credits {KEY}"},
        "choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": "error"}],
    }
    first = chunk(choice("Hel", role="assistant")).model_dump(mode="json", exclude_none=True)
    reply = sse(first, error_chunk, named=False) + "data: [DONE]\n\n"
    client = real_client(OPENROUTER_BASE_URL, reply, [])
    p = OpenAICompatProvider("openrouter", MODEL, KEY, base_url=OPENROUTER_BASE_URL, client=client)

    events = p.stream(req("x"))
    assert next(events) == TextDelta("Hel")
    with pytest.raises(AIError) as error:
        next(events)
    assert str(error.value) == "Your OpenRouter account is out of credits."
    assert_hides_provider_text(error.value)


# --- Through practice setup ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("cfg", "base_url", "item"),
    [
        (AppConfig("openai", MODEL), "https://api.openai.com/v1", text_delta("OK")),
        (AppConfig("openrouter", MODEL), OPENROUTER_BASE_URL, chunk(choice("OK"))),
        (AppConfig("litellm", MODEL, PROXY), PROXY, chunk(choice("OK"))),
    ],
    ids=["openai", "openrouter", "litellm"],
)
def test_the_setup_test_call_reaches_the_adapter(monkeypatch, cfg, base_url, item):
    store_key(cfg.provider, KEY)
    items = [item]
    if cfg.provider == "openai":
        items.append(finished(message(output_text("OK"))))
    client = FakeClient(Reply(items))
    built = []
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: built.append(kw) or client)

    assert setup_flow.default_test_call(cfg) == "OK"
    headers = {"Authorization": f"Bearer {KEY}", **NO_SYSTEM_INFO}
    assert built == [{"api_key": KEY, "base_url": base_url, "default_headers": headers}]
    ((_, kw),) = client.calls
    assert kw.get("max_output_tokens", kw.get("max_completion_tokens")) == 16


# A reply with no text, stopped at the setup call's 16 tokens: a reasoning model can spend
# them all reasoning.
OUT_OF_TOKENS = {
    "openai": finished(
        {"type": "reasoning", "id": "rs_1", "summary": []},
        kind="response.incomplete",
        status="incomplete",
        incomplete_details={"reason": "max_output_tokens"},
    ),
    "openrouter": chunk(choice("", finish_reason="length"), usage=chat_usage(8, 16)),
    "litellm": chunk(choice("", finish_reason="length"), usage=chat_usage(8, 16)),
}


@pytest.mark.parametrize("provider", ["openai", "openrouter", "litellm"])
def test_an_empty_reply_cut_off_at_the_setup_limit_still_connects(ctx, monkeypatch, provider):
    client = FakeClient(Reply([OUT_OF_TOKENS[provider]]))
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: client)
    choice = setup_flow.PROVIDERS.index(provider)  # PROVIDERS here is this file's own list
    if provider == "litellm":  # no picks: the model is typed, and the proxy's address asked
        ctx.ui = FakeUI(choices=[choice], texts=["my-model", PROXY], secrets=[KEY])
    else:
        ctx.ui = FakeUI(choices=[choice, None], secrets=[KEY])  # Enter: the default pick

    setup_flow.run_setup(ctx, test_call=setup_flow.default_test_call)

    model = DEFAULT_MODELS[provider] or "my-model"
    assert f"✓ Connected to {RUNTIME_LABELS[provider]} ({model})" in ctx.ui.text
    ((_, kw),) = client.calls
    assert kw["model"] == model
    assert kw.get("max_output_tokens", kw.get("max_completion_tokens")) == 16


# --- Live (paid; run by hand) --------------------------------------------------------------


def _live_provider(name: str, key: str):
    if name == "openai":
        return OpenAIResponsesProvider(DEFAULT_MODELS["openai"], key)
    return OpenAICompatProvider(
        "openrouter", DEFAULT_MODELS["openrouter"], key, base_url=OPENROUTER_BASE_URL
    )


@pytest.mark.live
@pytest.mark.parametrize("name", ["openai", "openrouter"])
def test_live_round_trip(name):
    """Runs only with `-m live`, with a real key; each costs a few tokens.

    The key never reaches pytest's output. pytest prints the arguments of the frames in a
    traceback, so a failure is reported as one redacted line without one; the assertion
    names only the reply; and log records are redacted as they are made.
    """
    found = find_key(name)  # registers the key with redact, too
    if found is None:
        pytest.skip(
            f"No {RUNTIME_LABELS[name]} key: run `practice setup` or set {KEY_ENV_VARS[name]}."
        )
    install_global_redaction()  # conftest undoes it after the test
    try:
        reply = complete(_live_provider(name, found[0]), req("Reply with the word OK.")).text
    except Exception as error:  # noqa: BLE001 - whatever it is, report it without a traceback
        pytest.fail(redact(f"{type(error).__name__}: {error}"), pytrace=False)
    assert "OK" in reply


# A question that only a search answers well, so the model searches and cites what it read.
LIVE_SEARCH_QUESTION = (
    "Search the web: what is the newest stable Python release listed on python.org today? "
    "Answer in one sentence and cite the page you used."
)


@pytest.mark.live
@pytest.mark.parametrize("name", ["openai", "openrouter"])
def test_live_web_search_cites_its_sources(name, monkeypatch):
    """Runs only with `-m live`, with a real key. Each costs tokens, the search results
    among them, and the provider's web search fee.

    It asks a real question that needs a search, as `practice ask --web` does, and checks two
    things against the real API: that OpenRouter's citations arrive somewhere in the stream the
    adapter reads (a chunk's delta, or a message a chunk carries), and that the search count
    OpenAI's adapter gives is the one the real reply reports. The model may only open a page it
    already knows, which isn't a billable search, so the count can be 0 (a live run has done that):
    it must equal the final Response's `tool_usage.web_search.num_requests`, or, without
    `tool_usage`, its `web_search_call` items whose action is a search. The key stays out of the
    output, as in test_live_round_trip.
    """
    found = find_key(name)  # registers the key with redact, too
    if found is None:
        pytest.skip(
            f"No {RUNTIME_LABELS[name]} key: run `practice setup` or set {KEY_ENV_VARS[name]}."
        )
    install_global_redaction()  # conftest undoes it after the test
    finals = []  # the final Response each OpenAI stream reads its usage from
    read_usage = openai_adapter._response_usage

    def keep_final(final):
        finals.append(final)
        return read_usage(final)

    monkeypatch.setattr(openai_adapter, "_response_usage", keep_final)
    provider = _live_provider(name, found[0])
    try:
        response = complete(provider, req(LIVE_SEARCH_QUESTION, web=True))
    except Exception as error:  # noqa: BLE001 - whatever it is, report it without a traceback
        pytest.fail(redact(f"{type(error).__name__}: {error}"), pytrace=False)
    citations = response.citations
    assert citations, f"{RUNTIME_LABELS[name]}'s reply came back without sources."
    if name == "openai":  # OpenRouter may leave its search count out of the usage it sends
        (final,) = finals
        if final.tool_usage is not None:
            reported = final.tool_usage.web_search.num_requests
        else:
            reported = sum(
                1
                for item in final.output
                if item.type == "web_search_call" and item.action.type == "search"
            )
        searches = response.usage.web_searches
        assert searches == reported, (
            f"OpenAI reports {reported} web searches; the app counts {searches}."
        )
