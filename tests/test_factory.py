"""Building the configured provider, and asking it through the app context.

The keys are made up and built by concatenation, so no key-shaped string sits in the source.
Adapter modules are stand-ins put in sys.modules: nothing here can reach a network.
"""

import sys
from types import SimpleNamespace

import pytest
from fakes import FakeProvider

from aep import setup_flow
from aep.ai import factory
from aep.ai.base import AIRequest, AIResponse, Done, Message, MissingExtraError, TextDelta
from aep.ai.capabilities import Capabilities
from aep.ai.factory import ask_complete, ask_provider, get_provider
from aep.ai.keys import store_key
from aep.config import AppConfig
from aep.errors import NotConfiguredError

KEY = "sk-ant-api03-" + "k" * 40
PROXY = "http://localhost:4000"
REQUEST = AIRequest(system="s", messages=(Message("user", "hi"),), web_search=True)


def test_missing_config():
    with pytest.raises(NotConfiguredError, match="isn't set up") as error:
        get_provider(None)
    assert error.value.hint == "Run `practice setup`."


@pytest.mark.parametrize(
    ("cfg", "message", "hint"),
    [
        (
            AppConfig("anthropic", "claude-opus-5-5"),
            "No Claude (Anthropic) key found.",
            "Run `practice setup`, or set ANTHROPIC_API_KEY.",
        ),
        # Outside setup's choices, a provider goes by its name without "(untested)".
        (
            AppConfig("gemini", "m"),
            "No Gemini key found.",
            "Run `practice setup`, or set GEMINI_API_KEY.",
        ),
        (
            AppConfig("litellm", "m", PROXY),
            "No LiteLLM proxy key found.",
            "Run `practice setup`, or set LITELLM_API_KEY.",
        ),
    ],
    ids=["anthropic", "gemini", "litellm"],
)
def test_missing_key_names_env_var(memory_keyring, cfg, message, hint):
    with pytest.raises(NotConfiguredError) as error:
        get_provider(cfg)
    assert str(error.value) == message
    assert error.value.hint == hint


@pytest.mark.parametrize(
    ("cfg", "sdk", "package", "extra"),
    [
        (AppConfig("anthropic", "m"), "anthropic", "anthropic", "anthropic"),
        (AppConfig("openai", "m"), "openai", "openai", "openai"),
        (AppConfig("openrouter", "m"), "openai", "openai", "openai"),
        # The proxy is reached through the openai library: no litellm library is involved.
        (AppConfig("litellm", "m", PROXY), "openai", "openai", "openai"),
        (AppConfig("gemini", "m"), "google.genai", "google-genai", "gemini"),
    ],
    ids=["anthropic", "openai", "openrouter", "litellm", "gemini"],
)
def test_missing_extra_names_the_library_and_the_install_command(
    monkeypatch, cfg, sdk, package, extra
):
    store_key(cfg.provider, KEY)
    monkeypatch.setitem(sys.modules, sdk, None)
    with pytest.raises(MissingExtraError) as error:
        get_provider(cfg)
    assert str(error.value) == f"The {package} library isn't installed."
    assert error.value.hint == f"Run: uv sync --extra {extra}"


def test_an_adapter_that_does_not_import_is_a_missing_extra(monkeypatch):
    store_key("anthropic", KEY)
    monkeypatch.setitem(sys.modules, "aep.ai.anthropic_adapter", None)
    with pytest.raises(MissingExtraError):
        get_provider(AppConfig("anthropic", "m"))


@pytest.mark.parametrize(
    ("provider", "missing"),
    [("anthropic", "anthropic.types"), ("gemini", "google"), ("gemini", "google.genai")],
)
def test_a_missing_sdk_module_is_a_missing_extra(monkeypatch, provider, missing):
    store_key(provider, KEY)

    def import_module(name):
        raise ModuleNotFoundError(f"No module named {missing!r}", name=missing)

    monkeypatch.setattr(factory.importlib, "import_module", import_module)
    with pytest.raises(MissingExtraError):
        get_provider(AppConfig(provider, "m"))


@pytest.mark.parametrize(
    "error",
    [
        ImportError("cannot import name 'gone' from 'anthropic'"),
        ModuleNotFoundError("No module named 'some_dependency'", name="some_dependency"),
    ],
    ids=["import-error", "another-module"],
)
def test_an_adapter_that_fails_to_import_otherwise_is_not_a_missing_extra(monkeypatch, error):
    # A bug in the adapter's own imports must show as itself, not as "isn't installed".
    store_key("anthropic", KEY)
    real_import_module = factory.importlib.import_module

    def import_module(name):
        if name == "aep.ai.anthropic_adapter":
            raise error
        return real_import_module(name)

    monkeypatch.setattr(factory.importlib, "import_module", import_module)
    with pytest.raises(ImportError) as raised:
        get_provider(AppConfig("anthropic", "m"))
    assert raised.value is error


def test_an_unknown_provider_is_not_configured():
    with pytest.raises(NotConfiguredError, match="Unknown provider 'fake'") as error:
        get_provider(AppConfig("fake", "m"))
    assert error.value.hint == "Run `practice setup`."


@pytest.mark.parametrize("base_url", [None, ""])
def test_litellm_without_a_base_url_never_builds_a_client(monkeypatch, base_url):
    # With no base URL the OpenAI SDK would send the proxy key to api.openai.com.
    store_key("litellm", KEY)
    imported = []
    monkeypatch.setattr(factory.importlib, "import_module", imported.append)
    with pytest.raises(NotConfiguredError) as error:
        get_provider(AppConfig("litellm", "m", base_url))
    assert error.value.hint == "Run `practice setup`, or set AEP_BASE_URL."
    assert imported == []


@pytest.mark.parametrize(
    ("cfg", "module", "cls", "args", "kwargs"),
    [
        (AppConfig("anthropic", "m"), "anthropic", "AnthropicProvider", ("m", KEY), {}),
        (AppConfig("openai", "m"), "openai", "OpenAIResponsesProvider", ("m", KEY), {}),
        (
            AppConfig("openrouter", "m"),
            "openai",
            "OpenAICompatProvider",
            ("openrouter", "m", KEY),
            {"base_url": "https://openrouter.example/v1"},
        ),
        (
            AppConfig("litellm", "m", PROXY),
            "openai",
            "OpenAICompatProvider",
            ("litellm", "m", KEY),
            {"base_url": PROXY},
        ),
        (AppConfig("gemini", "m"), "gemini", "GeminiProvider", ("m", KEY), {}),
    ],
    ids=lambda value: getattr(value, "provider", ""),
)
def test_each_provider_gets_its_adapter_and_key(monkeypatch, cfg, module, cls, args, kwargs):
    store_key(cfg.provider, KEY)
    built = object()
    calls = []

    def construct(*args, **kwargs):
        calls.append((args, kwargs))
        return built

    adapter = SimpleNamespace(
        OPENROUTER_BASE_URL="https://openrouter.example/v1", **{cls: construct}
    )
    monkeypatch.setitem(sys.modules, f"aep.ai.{module}_adapter", adapter)

    assert get_provider(cfg) is built
    assert calls == [(args, kwargs)]


def test_a_provider_without_a_constructor_here_is_refused():
    # get_provider refuses names it has no adapter for; _build names each provider it
    # builds, so a provider added to one list and not the other fails loudly.
    with pytest.raises(ValueError, match="'fake'"):
        factory._build(AppConfig("fake", "m"), KEY, SimpleNamespace())


def test_the_key_can_come_from_the_env_argument(monkeypatch):
    adapter = SimpleNamespace(AnthropicProvider=lambda model, key: (model, key))
    monkeypatch.setitem(sys.modules, "aep.ai.anthropic_adapter", adapter)
    cfg = AppConfig("anthropic", "m")
    assert get_provider(cfg, env={"ANTHROPIC_API_KEY": KEY}) == ("m", KEY)


# --- Through the app context ---------------------------------------------------------------


@pytest.fixture
def fake(ctx):
    provider = FakeProvider(["hello world"], caps=Capabilities(True, True, False))
    ctx.config = AppConfig("anthropic", "m")
    built = []
    ctx.provider_factory = lambda cfg: built.append(cfg) or provider
    provider.built = built
    return provider


def test_ask_provider_streams_with_fallbacks_applied(ctx, fake):
    events = list(ask_provider(ctx, REQUEST))

    assert fake.built == [ctx.config]
    assert fake.requests[0].web_search is False
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "hello world"
    note = "Web search isn't available for fake; answered without it."
    assert events[-1] == Done(AIResponse("hello world", notes=(note,)))
    assert fake.closed


def test_fallback_notes_come_before_the_providers(ctx, fake, monkeypatch):
    def stream(req):
        yield Done(AIResponse("x", notes=("from the provider",)))

    monkeypatch.setattr(fake, "stream", stream)
    monkeypatch.setattr(fake, "name", "litellm")
    assert ask_complete(ctx, REQUEST).notes == (
        "Web search isn't available for LiteLLM proxy; answered without it.",
        "from the provider",
    )


def test_ask_complete_drains_ask_provider(ctx, fake):
    assert ask_complete(ctx, REQUEST).text == "hello world"
    assert fake.closed


def test_closing_ask_provider_early_closes_the_providers_stream(ctx, fake):
    events = ask_provider(ctx, REQUEST)
    next(events)
    assert not fake.closed
    events.close()
    assert fake.closed


def test_ask_provider_without_a_factory_uses_the_configured_provider(ctx):
    with pytest.raises(NotConfiguredError, match="isn't set up"):
        ask_complete(ctx, REQUEST)


# --- The setup test call -------------------------------------------------------------------


def test_default_test_call_asks_for_a_short_reply(monkeypatch):
    provider = FakeProvider(["OK"])
    cfg = AppConfig("anthropic", "m")
    monkeypatch.setattr(setup_flow, "get_provider", lambda c: provider if c == cfg else None)

    assert setup_flow.default_test_call(cfg) == "OK"
    assert provider.requests == [
        AIRequest(system="Reply with OK.", messages=(Message("user", "ping"),), max_tokens=16)
    ]
