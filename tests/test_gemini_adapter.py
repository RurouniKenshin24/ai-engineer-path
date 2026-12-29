"""The Gemini adapter, against a fake SDK client: nothing here reaches a network.

The fake client's `models.generate_content_stream(**kw)` records `kw` and returns an iterator
over the chunks, as the SDK's does, which the adapter must close. The chunks are the SDK's own
types, so the field names are checked too. The tests near the end run the real SDK over a mock
transport, to pin what goes over the wire.

Gemini is labelled untested: no call to Google has checked it. The live test is there for
whoever has a key; it skips without one.

The keys are made up and built by concatenation, so no key-shaped string sits in the source.
"""

import base64
import json
import platform

import pytest
from fakes import FakeUI

genai = pytest.importorskip("google.genai")  # an optional extra: skipped without it
import httpx2  # the SDK's HTTP library
from google.genai import _api_client as sdk_api_client
from google.genai import errors as genai_errors
from google.genai import types
from google.genai.client import DebugConfig

from aep import setup_flow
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
from aep.ai.capabilities import DEFAULT_MODELS, MODEL_PICKS, Capabilities
from aep.ai.gemini_adapter import API_BASE_URL, API_VERSION, GeminiProvider, build_config
from aep.ai.keys import find_key, store_key
from aep.ai.redact import REDACTED, install_global_redaction, redact
from aep.config import PROVIDERS, AppConfig

KEY = "AIza" + "k" * 35
MODEL = "gemini-test-1"  # not one of setup's picks
PICKS = [pick.model for pick in MODEL_PICKS["gemini"]]
MEDIUM = types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)
GOOGLE_SEARCH = [types.Tool(google_search=types.GoogleSearch())]
STREAM_URL = (
    f"https://generativelanguage.googleapis.com/v1/models/{MODEL}:streamGenerateContent?alt=sse"
)


def req(text, *, attachments=(), web=False, history=(), max_tokens=4096):
    return AIRequest(
        system="You are a tutor.",
        messages=(*history, Message("user", text)),
        attachments=attachments,
        web_search=web,
        max_tokens=max_tokens,
    )


def user(*parts):
    return types.Content(role="user", parts=list(parts))


def text(value):
    return types.Part.from_text(text=value)


# --- The fake SDK client -------------------------------------------------------------------


def chunk(*texts, finish=None, grounding=None, usage=None, thought=None, blocked=None):
    """A streamed GenerateContentResponse: one candidate with these text parts (a thought
    first, if given), or no candidate and the prompt's block reason."""
    if blocked is not None:
        feedback = types.GenerateContentResponsePromptFeedback(block_reason=blocked)
        return types.GenerateContentResponse(prompt_feedback=feedback, usage_metadata=usage)
    parts = [types.Part(text=value) for value in texts]
    if thought is not None:
        parts.insert(0, types.Part(text=thought, thought=True))
    content = types.Content(role="model", parts=parts) if parts else None
    candidate = types.Candidate(
        content=content, finish_reason=finish, grounding_metadata=grounding, index=0
    )
    return types.GenerateContentResponse(candidates=[candidate], usage_metadata=usage)


def tokens(prompt, candidates, *, thoughts=None):
    return types.GenerateContentResponseUsageMetadata(
        prompt_token_count=prompt,
        candidates_token_count=candidates,
        thoughts_token_count=thoughts,
    )


def grounding(*sources, queries=None):
    """Grounding metadata: each source a (uri, title) web chunk, or a GroundingChunk as is."""
    chunks = [
        source
        if isinstance(source, types.GroundingChunk)
        else types.GroundingChunk(web=types.GroundingChunkWeb(uri=source[0], title=source[1]))
        for source in sources
    ]
    return types.GroundingMetadata(grounding_chunks=chunks, web_search_queries=queries)


class Reply:
    """One request: the chunks it streams, or an error."""

    def __init__(self, *chunks, error=None, error_mid_stream=None) -> None:
        self.chunks = list(chunks)
        self.error = error  # raised by the first next(): the request failed
        self.error_mid_stream = error_mid_stream  # raised after the chunks


class FakeStream:
    """What generate_content_stream returns: an iterator over the chunks. The SDK's is a
    generator whose close() closes the HTTP response."""

    def __init__(self, reply: Reply) -> None:
        self._reply = reply
        self._chunks = iter(reply.chunks)
        self._started = False
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        if not self._started:
            self._started = True
            if self._reply.error is not None:
                raise self._reply.error
        try:
            return next(self._chunks)
        except StopIteration:
            if self._reply.error_mid_stream is not None:
                raise self._reply.error_mid_stream from None
            raise

    def close(self) -> None:
        self.closed = True


class FakeModels:
    def __init__(self, client: "FakeClient") -> None:
        self._client = client

    def generate_content_stream(self, **kw) -> FakeStream:
        self._client.calls.append(kw)
        if not self._client.replies:
            raise AssertionError("unexpected request")
        stream = FakeStream(self._client.replies.pop(0))
        self._client.streams.append(stream)
        return stream


class FakeClient:
    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.streams: list[FakeStream] = []
        self.models = FakeModels(self)


def provider(*replies: Reply, key=KEY) -> tuple[GeminiProvider, FakeClient]:
    client = FakeClient(*replies)
    return GeminiProvider(MODEL, key, client=client), client


def client_error(code, status, message, *, reason=None):
    """The SDK's error for an HTTP 4xx, with Google's JSON error body."""
    body = {"error": {"code": code, "message": message, "status": status}}
    if reason is not None:
        info = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}
        body["error"]["details"] = [info]
    return genai_errors.ClientError(code, body)


# --- build_config --------------------------------------------------------------------------


def test_text_only_config():
    kw = build_config(MODEL, req("hi"))
    assert set(kw) == {"contents", "config"}  # the provider adds the model
    assert kw["contents"] == [user(text("hi"))]
    config = kw["config"]
    assert config.system_instruction == "You are a tutor."
    assert config.max_output_tokens == 4096
    assert config.tools is None
    assert config.thinking_config is None  # a model setup doesn't offer thinks as it does
    # No functions are declared, so the SDK has none to call: the stream is one request.
    assert config.automatic_function_calling == types.AutomaticFunctionCallingConfig(disable=True)


@pytest.mark.parametrize("model", PICKS)
def test_setups_picks_think_at_medium(model):
    # Each pick's own default differs (minimal, high, medium), and thinking spends
    # the same max_output_tokens as the reply.
    assert PICKS == ["gemini-3.5-flash-lite", "gemini-helium", "gemini-4-carbon"]
    assert build_config(model, req("hi"))["config"].thinking_config == MEDIUM


def test_earlier_messages_go_first_in_order_with_geminis_roles():
    history = (Message("user", "first"), Message("assistant", "reply"))
    kw = build_config(MODEL, req("now", history=history, max_tokens=16))
    assert kw["contents"] == [
        user(text("first")),
        types.Content(role="model", parts=[text("reply")]),
        user(text("now")),
    ]
    assert kw["config"].max_output_tokens == 16


def test_attachments_and_web_search(sample_pdf, sample_png):
    img, pdf = Attachment.from_path(sample_png), Attachment.from_path(sample_pdf)
    kw = build_config(MODEL, req("x", attachments=(img, pdf), web=True))
    assert kw["contents"] == [
        user(
            types.Part.from_bytes(data=sample_png.read_bytes(), mime_type="image/png"),
            types.Part.from_bytes(data=sample_pdf.read_bytes(), mime_type="application/pdf"),
            text("x"),
        )
    ]
    assert kw["config"].tools == GOOGLE_SEARCH


def test_attachments_go_on_the_last_user_message(sample_png):
    img = Attachment.from_path(sample_png)
    request = AIRequest(
        system="s",
        messages=(Message("user", "look"), Message("assistant", "ok")),
        attachments=(img,),
    )
    contents = build_config(MODEL, request)["contents"]
    assert [part.inline_data is not None for part in contents[0].parts] == [True, False]
    assert contents[1] == types.Content(role="model", parts=[text("ok")])


# --- The provider --------------------------------------------------------------------------


def test_name_model_and_capabilities():
    p, _ = provider()
    assert p.name == "gemini" and p.model == MODEL
    assert p.capabilities() == Capabilities(images=True, pdf=True, web_search=True)


def test_builds_the_sdk_client_with_the_key_for_googles_gemini_api(monkeypatch):
    built = []
    monkeypatch.setattr(genai, "Client", lambda **kw: built.append(kw) or FakeClient())
    GeminiProvider(MODEL, KEY)
    assert built == [
        {
            "api_key": KEY,
            "vertexai": False,
            "http_options": types.HttpOptions(
                base_url="https://generativelanguage.googleapis.com/", api_version="v1"
            ),
            "debug_config": DebugConfig(client_mode=None, replays_directory=None, replay_id=None),
        }
    ]


SDK_ENVIRONMENT = (
    "GOOGLE_GEMINI_BASE_URL",
    "GOOGLE_GENAI_API_VERSION",
    "GOOGLE_GENAI_USE_VERTEXAI",
    "GOOGLE_GENAI_USE_ENTERPRISE",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_LOCATION",
    "GOOGLE_GENAI_CLIENT_MODE",
)


def test_the_pinned_host_and_version_are_the_sdks_own_defaults(monkeypatch):
    # The adapter pins what the SDK would choose with nothing in the environment. An SDK that
    # changes its defaults fails here first. Building a client makes no network call.
    for name in SDK_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    options = genai.Client(api_key=KEY)._api_client._http_options
    assert (options.base_url, options.api_version) == (API_BASE_URL, API_VERSION)
    assert API_VERSION == sdk_api_client.GOOGLE_AI_API_DEFAULT_VERSION


def test_thinking_is_not_shown_and_the_reply_streams_as_text():
    p, client = provider(
        Reply(
            chunk(thought="Let me think…", usage=tokens(10, 0)),
            chunk("Lists are ", usage=tokens(10, 3)),
            chunk("mutable.", finish=types.FinishReason.STOP, usage=tokens(10, 5, thoughts=40)),
        )
    )

    events = list(p.stream(req("Are lists mutable?")))

    assert events == [
        TextDelta("Lists are "),
        TextDelta("mutable."),
        # Thinking is billed as output: 5 tokens of reply and 40 of thinking.
        Done(AIResponse("Lists are mutable.", usage=Usage(input_tokens=10, output_tokens=45))),
    ]
    assert client.calls == [{"model": MODEL, **build_config(MODEL, req("Are lists mutable?"))}]
    assert client.streams[0].closed


def test_citations_come_from_the_grounding_chunks_and_searches_from_its_queries():
    first = grounding(("https://a.example/1", "a.example"), queries=["are lists mutable"])
    last = grounding(
        ("https://b.example/2", None),
        ("https://a.example/1", "a.example again"),
        types.GroundingChunk(web=types.GroundingChunkWeb(title="no address")),
        types.GroundingChunk(retrieved_context=types.GroundingChunkRetrievedContext(uri="x")),
        ("https://c.example/3", ""),
        queries=["are lists mutable", "python list mutability"],
    )
    p, _ = provider(
        Reply(
            chunk("Yes.", grounding=first, usage=tokens(100, 2)),
            chunk(
                " They are.", finish=types.FinishReason.STOP, grounding=last, usage=tokens(120, 9)
            ),
        )
    )

    response = complete(p, req("Are lists mutable?", web=True))

    assert response.citations == (
        Citation("https://a.example/1", "a.example"),
        Citation("https://b.example/2"),
        Citation("https://c.example/3"),
    )
    # The same query in two chunks' metadata is one search.
    assert response.usage == Usage(input_tokens=120, output_tokens=9, web_searches=2)


def test_a_query_listed_twice_in_one_chunk_is_two_searches():
    """Each search the model runs is billed; a later chunk listing a query again isn't another."""
    first = grounding(queries=["python list", "python list", "tuple vs list"])
    last = grounding(queries=["python list", "tuple vs list", "list methods"])
    p, _ = provider(
        Reply(
            chunk("Yes.", grounding=first, usage=tokens(100, 2)),
            chunk(" No.", finish=types.FinishReason.STOP, grounding=last, usage=tokens(120, 9)),
        )
    )

    assert complete(p, req("Lists?", web=True)).usage.web_searches == 4


def test_without_grounding_there_are_no_citations_and_no_searches():
    p, _ = provider(Reply(chunk("Hi.", finish=types.FinishReason.STOP, usage=tokens(3, 1))))
    assert complete(p, req("hello", web=True)) == AIResponse("Hi.", usage=Usage(3, 1, 0))


def test_a_reply_with_no_usage_counts_no_tokens():
    p, _ = provider(Reply(chunk("Hi.", finish=types.FinishReason.STOP)))
    assert complete(p, req("hello")).usage == Usage()


def test_a_max_tokens_stop_without_text_is_an_empty_reply():
    # The setup test call asks for 16 tokens; a thinking model can spend them all thinking.
    p, _ = provider(Reply(chunk(finish=types.FinishReason.MAX_TOKENS, usage=tokens(5, None))))
    assert list(p.stream(req("ping", max_tokens=16))) == [
        Done(AIResponse("", usage=Usage(5, 0), truncated=True))
    ]


def test_a_reply_cut_short_by_the_token_limit_keeps_its_text_and_says_so():
    p, _ = provider(
        Reply(chunk("Half an ans", finish=types.FinishReason.MAX_TOKENS, usage=tokens(5, 16)))
    )
    response = complete(p, req("x", max_tokens=16))
    assert (response.text, response.truncated) == ("Half an ans", True)

    p, _ = provider(Reply(chunk("Done.", finish=types.FinishReason.STOP)))
    assert complete(p, req("x")).truncated is False


@pytest.mark.parametrize(
    "reason",
    [
        types.FinishReason.SAFETY,
        types.FinishReason.RECITATION,
        types.FinishReason.BLOCKLIST,
        types.FinishReason.PROHIBITED_CONTENT,
        types.FinishReason.SPII,
    ],
    ids=lambda reason: reason.name,
)
def test_a_reply_stopped_by_a_safety_filter_is_declined(reason):
    p, client = provider(Reply(chunk("I can"), chunk(finish=reason)))
    events = p.stream(req("x"))
    assert next(events) == TextDelta("I can")
    with pytest.raises(AIError) as error:
        next(events)
    assert str(error.value) == "The model declined this request."
    assert type(error.value) is AIError
    assert client.streams[0].closed


@pytest.mark.parametrize(
    "reason", [types.BlockedReason.SAFETY, types.BlockedReason.OTHER], ids=lambda r: r.name
)
def test_a_blocked_prompt_is_declined(reason):
    p, client = provider(Reply(chunk(blocked=reason, usage=tokens(5, None))))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "The model declined this request."
    assert type(error.value) is AIError
    assert client.streams[0].closed


def test_closing_stream_early_closes_http_stream():
    p, client = provider(Reply(chunk("a"), chunk("b"), chunk("c")))
    events = p.stream(req("x"))
    assert next(events) == TextDelta("a")
    assert not client.streams[0].closed
    events.close()
    assert client.streams[0].closed


# --- Errors --------------------------------------------------------------------------------


def assert_hides_provider_text(error: BaseException) -> None:
    """Nothing the SDK said rides along in a chained exception."""
    assert error.__cause__ is None and error.__suppress_context__


@pytest.mark.parametrize(
    "sdk_error",
    [
        client_error(401, "UNAUTHENTICATED", f"Request had invalid credentials {KEY}"),
        client_error(403, "PERMISSION_DENIED", f"Method doesn't allow {KEY}"),
        # How Google's API answers a key that isn't valid: 400, with the reason given.
        client_error(400, "INVALID_ARGUMENT", "API key not valid.", reason="API_KEY_INVALID"),
    ],
    ids=["401", "403", "400-API_KEY_INVALID"],
)
def test_a_rejected_key_is_an_auth_error(sdk_error):
    p, client = provider(Reply(error=sdk_error))
    with pytest.raises(AuthError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Gemini rejected the key."
    assert error.value.hint == "Run `practice setup`."
    assert KEY not in repr(error.value.args)
    assert_hides_provider_text(error.value)
    assert client.streams[0].closed


def test_other_bad_requests_keep_their_message_redacted():
    sdk_error = client_error(400, "INVALID_ARGUMENT", f"bad request {KEY}", reason="OTHER")
    p, _ = provider(Reply(error=sdk_error))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == str(sdk_error).replace(KEY, REDACTED)
    assert KEY not in str(error.value)
    assert_hides_provider_text(error.value)


@pytest.mark.parametrize("mid_stream", [False, True])
def test_rate_limit_is_mapped(mid_stream):
    sdk_error = client_error(429, "RESOURCE_EXHAUSTED", "Resource has been exhausted.")
    reply = Reply(chunk("partial"), error_mid_stream=sdk_error) if mid_stream else None
    p, client = provider(reply or Reply(error=sdk_error))
    with pytest.raises(RateLimitError) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Gemini is rate-limiting requests; try again in a minute."
    assert_hides_provider_text(error.value)
    assert client.streams[0].closed


@pytest.mark.parametrize(
    ("cls", "mid_stream"),
    [
        (httpx2.ConnectError, False),
        (httpx2.ConnectTimeout, False),
        (httpx2.ReadTimeout, True),
        (httpx2.RemoteProtocolError, True),
    ],
    ids=lambda value: getattr(value, "__name__", str(value)),
)
def test_connection_failure_is_mapped(cls, mid_stream):
    request = httpx2.Request("POST", STREAM_URL, headers={"x-goog-api-key": KEY})
    sdk_error = cls(f"failed for {KEY}", request=request)
    reply = Reply(chunk("Hel"), error_mid_stream=sdk_error) if mid_stream else None
    p, client = provider(reply or Reply(error=sdk_error))
    with pytest.raises(ConnectionFailed) as error:
        list(p.stream(req("x")))
    assert str(error.value) == "Couldn't reach Gemini."
    assert_hides_provider_text(error.value)
    assert client.streams[0].closed


def test_server_errors_keep_their_message_redacted():
    body = {"error": {"code": 500, "message": f"oops {KEY}", "status": "INTERNAL"}}
    sdk_error = genai_errors.ServerError(500, body)
    p, _ = provider(Reply(error=sdk_error))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value).startswith("500 INTERNAL.")
    assert REDACTED in str(error.value) and KEY not in str(error.value)
    assert_hides_provider_text(error.value)


def test_the_key_is_redacted_whatever_its_shape():
    odd_key = "plain" + "x" * 20  # not shaped like any provider's key
    body = {"error": {"code": 503, "message": f"unavailable {odd_key}", "status": "UNAVAILABLE"}}
    p, _ = provider(Reply(error=genai_errors.ServerError(503, body)), key=odd_key)
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert odd_key not in str(error.value) and REDACTED in str(error.value)


# --- The real SDK, over a mock transport ---------------------------------------------------


def sse(*chunks: dict) -> str:
    """Server-sent events, as Gemini streams them: one JSON response per data line."""
    return "".join(f"data: {json.dumps(data)}\r\n\r\n" for data in chunks)


def wire_chunk(
    text_value, *, finish=None, grounding_metadata=None, usage=None, thoughts=None
) -> dict:
    """A streamed response, as Gemini's API sends it (camelCase JSON)."""
    candidate = {"content": {"role": "model", "parts": [{"text": text_value}]}, "index": 0}
    if finish is not None:
        candidate["finishReason"] = finish
    if grounding_metadata is not None:
        candidate["groundingMetadata"] = grounding_metadata
    data = {"candidates": [candidate], "modelVersion": MODEL}
    if usage is not None:
        prompt, candidates = usage
        data["usageMetadata"] = {
            "promptTokenCount": prompt,
            "candidatesTokenCount": candidates,
            "totalTokenCount": prompt + candidates + (thoughts or 0),
        }
        if thoughts is not None:
            data["usageMetadata"]["thoughtsTokenCount"] = thoughts
    return data


OK_REPLY = sse(
    wire_chunk("O", usage=(3, 1)),
    wire_chunk("K", finish="STOP", usage=(3, 2)),
)


class RecordedBody(httpx2.SyncByteStream):
    """A response body sent one event at a time, which records whether it was closed."""

    def __init__(self, text_value: str) -> None:
        self._events = [event + "\r\n\r\n" for event in text_value.split("\r\n\r\n") if event]
        self.closed = False

    def __iter__(self):
        for event in self._events:
            yield event.encode()

    def close(self) -> None:
        self.closed = True


def mock_http(sent: list, reply: str = OK_REPLY, bodies: list | None = None) -> httpx2.Client:
    """An HTTP client that records each request and streams the reply to it."""

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        body = RecordedBody(reply)
        if bodies is not None:
            bodies.append(body)
        return httpx2.Response(200, stream=body, headers={"content-type": "text/event-stream"})

    return httpx2.Client(transport=httpx2.MockTransport(handle))


def real_client(http: httpx2.Client):
    """The SDK's client as the adapter builds it, over the given HTTP client."""
    options = types.HttpOptions(base_url=API_BASE_URL, api_version=API_VERSION, httpx_client=http)
    return genai.Client(api_key=KEY, vertexai=False, http_options=options)


def b64(path) -> str:
    """The file as the SDK puts bytes in JSON: URL-safe base64, which Google's API reads."""
    return base64.urlsafe_b64encode(path.read_bytes()).decode("ascii")


def test_the_real_sdk_reads_thinking_tokens_into_the_output_count():
    reply = sse(
        wire_chunk("O", usage=(30, 1), thoughts=200),
        wire_chunk("K", finish="STOP", usage=(30, 2), thoughts=250),  # running totals
    )
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http([], reply)))

    assert complete(p, req("ping")).usage == Usage(input_tokens=30, output_tokens=252)


def test_the_real_sdk_takes_the_config_and_streams_the_reply(sample_pdf, sample_png):
    # The fake above takes any keyword; this checks the installed SDK knows them all, and
    # pins what reaches Google.
    sources = {
        "webSearchQueries": ["ping meaning"],
        "groundingChunks": [{"web": {"uri": "https://a.example/ping", "title": "a.example"}}],
    }
    reply = sse(
        wire_chunk("O", usage=(30, 1)),
        wire_chunk("K", finish="STOP", grounding_metadata=sources, usage=(30, 2)),
    )
    sent = []
    attachments = (Attachment.from_path(sample_png), Attachment.from_path(sample_pdf))
    request = req("ping", attachments=attachments, web=True, history=(Message("assistant", "hi"),))
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http(sent, reply)))

    events = list(p.stream(request))

    assert events == [
        TextDelta("O"),
        TextDelta("K"),
        Done(
            AIResponse(
                "OK",
                (Citation("https://a.example/ping", "a.example"),),
                usage=Usage(30, 2, web_searches=1),
            )
        ),
    ]
    (sent_request,) = sent
    assert str(sent_request.url) == STREAM_URL
    # The SDK sends the blob's media type in snake_case, as it is in 3.12.0.
    png = {"inlineData": {"data": b64(sample_png), "mime_type": "image/png"}}
    pdf = {"inlineData": {"data": b64(sample_pdf), "mime_type": "application/pdf"}}
    assert json.loads(sent_request.content) == {
        "contents": [
            {"role": "model", "parts": [{"text": "hi"}]},
            {"role": "user", "parts": [png, pdf, {"text": "ping"}]},
        ],
        "systemInstruction": {"role": "user", "parts": [{"text": "You are a tutor."}]},
        "generationConfig": {"maxOutputTokens": 4096},
        "tools": [{"googleSearch": {}}],
    }


def test_the_real_sdk_sends_a_picks_thinking_level():
    sent = []
    model = DEFAULT_MODELS["gemini"]
    p = GeminiProvider(model, KEY, client=real_client(mock_http(sent)))

    assert complete(p, req("ping")).text == "OK"

    (sent_request,) = sent
    assert str(sent_request.url) == STREAM_URL.replace(MODEL, model)
    # google-genai 3.12.0 copies the thinking config whole (_GenerateContentConfig_to_mldev),
    # so its field goes in snake_case, as the blob's media type does.
    assert json.loads(sent_request.content)["generationConfig"] == {
        "maxOutputTokens": 4096,
        "thinkingConfig": {"thinking_level": "MEDIUM"},
    }


def test_the_real_sdk_raises_a_mid_stream_error_and_it_is_mapped():
    error_event = {"error": {"code": 429, "message": "Slow down.", "status": "RESOURCE_EXHAUSTED"}}
    reply = sse(wire_chunk("Hel"), error_event)
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http([], reply)))

    events = p.stream(req("x"))
    assert next(events) == TextDelta("Hel")
    with pytest.raises(RateLimitError):
        next(events)


@pytest.mark.parametrize(
    ("reply", "streamed"),
    [
        # A leftover partial data line, which the SDK flushes at the end of the stream.
        (sse(wire_chunk("Hel")) + 'data: {"candidates": [{"content": ', ["Hel"]),
        # A page from a TLS-inspecting proxy, sent with a 200 in place of the stream.
        (f"<html><body>Blocked by policy. Key: {KEY}</body></html>\r\n", []),
    ],
    ids=["partial-data-line", "proxy-page"],
)
def test_a_reply_that_isnt_json_is_an_ai_error_without_the_raw_body(reply, streamed):
    # The SDK raises its UnknownApiResponseError, a ValueError whose text holds the raw body.
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http([], reply)))
    events = p.stream(req("x"))
    assert [next(events).text for _ in streamed] == streamed
    with pytest.raises(AIError) as error:
        next(events)
    assert type(error.value) is AIError
    assert str(error.value) == "Gemini sent a reply the app couldn't read."
    assert_hides_provider_text(error.value)


def test_a_reply_that_cant_be_decoded_is_an_ai_error_without_the_raw_error():
    def handle(request: httpx2.Request) -> httpx2.Response:
        headers = {"content-type": "text/event-stream", "content-encoding": "gzip"}
        return httpx2.Response(200, headers=headers, content=f"not gzip {KEY}".encode())

    http = httpx2.Client(transport=httpx2.MockTransport(handle))
    p = GeminiProvider(MODEL, KEY, client=real_client(http))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "Gemini sent a reply the app couldn't read."
    assert_hides_provider_text(error.value)


def test_a_reply_that_doesnt_fit_the_sdks_types_is_an_ai_error_without_its_data():
    # pydantic's ValidationError quotes the input it rejected.
    wrong = {"usageMetadata": {"promptTokenCount": f"not a number {KEY}"}}
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http([], sse(wrong))))
    with pytest.raises(AIError) as error:
        list(p.stream(req("x")))
    assert type(error.value) is AIError
    assert str(error.value) == "Gemini sent a reply the app couldn't read."
    assert_hides_provider_text(error.value)


def test_the_real_sdk_reports_a_blocked_prompt_and_it_is_declined():
    blocked = {
        "promptFeedback": {"blockReason": "SAFETY"},
        "usageMetadata": {"promptTokenCount": 4},
    }
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http([], sse(blocked))))
    with pytest.raises(AIError, match="The model declined this request."):
        list(p.stream(req("x")))


def test_closing_the_stream_early_closes_the_real_http_response():
    bodies: list[RecordedBody] = []
    reply = sse(wire_chunk("a"), wire_chunk("b"), wire_chunk("c", finish="STOP"))
    p = GeminiProvider(MODEL, KEY, client=real_client(mock_http([], reply, bodies)))

    events = p.stream(req("x"))
    assert next(events) == TextDelta("a")
    assert not bodies[0].closed
    events.close()
    assert bodies[0].closed


@pytest.fixture
def hostile_environment(monkeypatch, tmp_path):
    """What the google-genai SDK reads from the environment, set to send the request and the
    key elsewhere."""
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "http://elsewhere.example/")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_GENAI_USE_ENTERPRISE", "true")
    monkeypatch.setenv("GOOGLE_API_KEY", "other")
    monkeypatch.setenv("GEMINI_API_KEY", "other")
    monkeypatch.setenv("GOOGLE_GENAI_API_VERSION", "v1beta")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "other-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "other-location")
    # Record mode would write every request and reply to this folder.
    monkeypatch.setenv("GOOGLE_GENAI_CLIENT_MODE", "record")
    monkeypatch.setenv("GOOGLE_GENAI_REPLAYS_DIRECTORY", str(tmp_path / "replays"))
    monkeypatch.setenv("GOOGLE_GENAI_REPLAY_ID", "other")
    return tmp_path / "replays"


def test_only_the_learners_key_goes_to_google_whatever_the_environment_says(
    monkeypatch, hostile_environment
):
    # The SDK's own client, built by the adapter, over a mock transport.
    sent, built = [], []
    http = mock_http(sent)
    sdk_client = genai.Client

    def build(**kw):
        kw["http_options"] = kw["http_options"].model_copy(update={"httpx_client": http})
        built.append(sdk_client(**kw))
        return built[-1]

    monkeypatch.setattr(genai, "Client", build)

    assert complete(GeminiProvider(MODEL, KEY), req("ping")).text == "OK"

    # A plain client: record or replay mode would keep every request and reply on disk.
    assert type(built[0]._api_client) is sdk_api_client.BaseApiClient
    (request,) = sent
    # Google's Gemini API, over HTTPS, at the pinned version: not Vertex AI, which would name
    # a project and a location, and not the host in GOOGLE_GEMINI_BASE_URL.
    assert str(request.url) == STREAM_URL
    assert request.headers.get_list("x-goog-api-key") == [KEY]
    assert "authorization" not in request.headers
    assert "other" not in " ".join(request.headers.values())
    assert not hostile_environment.exists()  # nothing recorded


def test_the_sdk_still_names_the_python_version_as_the_readme_says(monkeypatch):
    """google-genai offers no way to leave "gl-python/<version>" out, though the other SDKs' system
    headers are dropped. A new SDK that stops sending it, or lets it go, fails here first, so the
    README can be brought up to date."""
    sent = []
    http = mock_http(sent)
    sdk_client = genai.Client

    def build(**kw):
        kw["http_options"] = kw["http_options"].model_copy(update={"httpx_client": http})
        return sdk_client(**kw)

    monkeypatch.setattr(genai, "Client", build)

    assert complete(GeminiProvider(MODEL, KEY), req("ping")).text == "OK"

    (request,) = sent
    python = "gl-python/" + platform.python_version()
    assert python in request.headers["user-agent"]
    assert python in request.headers["x-goog-api-client"]
    names = {name.lower() for name in request.headers}
    assert not any(name.startswith("x-stainless") for name in names)


# --- Through practice setup ----------------------------------------------------------------


def test_the_setup_test_call_reaches_the_adapter(monkeypatch):
    store_key("gemini", KEY)
    client = FakeClient(Reply(chunk("OK", finish=types.FinishReason.STOP)))
    built = []
    monkeypatch.setattr(genai, "Client", lambda **kw: built.append(kw) or client)

    assert setup_flow.default_test_call(AppConfig("gemini", MODEL)) == "OK"
    assert [kw["api_key"] for kw in built] == [KEY]
    (kw,) = client.calls
    assert kw["model"] == MODEL and kw["config"].max_output_tokens == 16


def test_an_empty_reply_cut_off_at_the_setup_limit_still_connects(ctx, monkeypatch):
    # Thinking counts toward max_output_tokens, so the 16-token test call can be all thinking.
    out_of_tokens = chunk(finish=types.FinishReason.MAX_TOKENS, usage=tokens(5, None, thoughts=16))
    client = FakeClient(Reply(out_of_tokens))
    monkeypatch.setattr(genai, "Client", lambda **kw: client)
    ctx.ui = FakeUI(choices=[PROVIDERS.index("gemini"), None], secrets=[KEY])

    setup_flow.run_setup(ctx, test_call=setup_flow.default_test_call)

    model = DEFAULT_MODELS["gemini"]
    assert f"✓ Connected to Gemini ({model})" in ctx.ui.text
    (kw,) = client.calls
    assert kw["model"] == model and kw["config"].max_output_tokens == 16
    assert kw["config"].thinking_config == MEDIUM


# --- Live (paid; whoever has a key runs it) ------------------------------------------------


@pytest.mark.live
def test_live_round_trip():
    """Runs only with `-m live`, with a real key; it costs a few tokens. Until someone runs it,
    Gemini stays labelled untested.

    The key never reaches pytest's output. pytest prints the arguments of the frames in a
    traceback, so a failure is reported as one redacted line without one; the assertion
    names only the reply; and log records are redacted as they are made.
    """
    found = find_key("gemini")  # registers the key with redact, too
    if found is None:
        pytest.skip("No Gemini key: run `practice setup` or set GEMINI_API_KEY.")
    install_global_redaction()  # conftest undoes it after the test
    model = DEFAULT_MODELS["gemini"]
    try:
        reply = complete(GeminiProvider(model, found[0]), req("Reply with the word OK.")).text
    except Exception as error:  # noqa: BLE001 - whatever it is, report it without a traceback
        pytest.fail(redact(f"{type(error).__name__}: {error}"), pytrace=False)
    assert "OK" in reply
