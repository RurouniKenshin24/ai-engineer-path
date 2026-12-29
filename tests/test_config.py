import os
import sys

import pytest
from fakes import FakeUI
from typer.testing import CliRunner

from aep.ai.capabilities import DEFAULT_MODELS, DEFAULT_TIER, MODEL_PICKS, above_model_cap
from aep.app import build_context
from aep.cli import app
from aep.config import (
    PROVIDER_LABELS,
    PROVIDERS,
    RUNTIME_LABELS,
    UNTESTED_PROVIDERS,
    AppConfig,
    config_path,
    env_settings,
    is_this_machine,
    load_config,
    save_config,
)
from aep.errors import AEPError, NotConfiguredError
from aep.paths import config_dir
from aep.shell.app import status_text

SETUP_HINT = "Run `practice setup` to write it again."
BASE_URL_HINT = "Change the base URL, or run `practice setup`."


def test_config_lives_in_the_config_folder():
    assert config_path() == config_dir() / "config.toml"


def test_every_provider_has_a_label_and_a_default_model():
    assert set(PROVIDER_LABELS) == set(DEFAULT_MODELS) == set(PROVIDERS)
    assert UNTESTED_PROVIDERS == {"gemini", "litellm"}
    for provider in UNTESTED_PROVIDERS:
        assert PROVIDER_LABELS[provider].endswith("(untested)")
    assert DEFAULT_MODELS["anthropic"] == "claude-sonnet-5-6"
    assert DEFAULT_MODELS["litellm"] == ""  # the proxy decides; setup asks for it


def test_each_default_model_is_its_providers_one_default_pick():
    assert set(MODEL_PICKS) == set(PROVIDERS)
    for provider, picks in MODEL_PICKS.items():
        defaults = [pick.model for pick in picks if pick.tier == DEFAULT_TIER]
        assert defaults == ([DEFAULT_MODELS[provider]] if picks else []), provider


def test_the_model_picks_and_their_prices_go_up_to_opus_level():
    """Cheaper defaults, with a budget and a premium model beside each (US dollars per
    million tokens, input and output, as checked on the providers' pages on 2026-12-22). Nothing
    above each provider's Opus level, so OpenAI and OpenRouter have no Premium."""
    picks = {
        provider: [(p.tier, p.model, p.input_price, p.output_price) for p in options]
        for provider, options in MODEL_PICKS.items()
    }
    assert picks == {
        "anthropic": [
            ("Budget", "claude-haiku-5-5", 0.10, 0.50),
            (DEFAULT_TIER, "claude-sonnet-5-6", 2, 10),
            ("Premium", "claude-opus-5-6", 4, 20),
        ],
        "openai": [
            ("Budget", "gpt-6-luna", 0.10, 0.50),
            ("Lower cost", "gpt-6.1-terra", 1, 5),
            (DEFAULT_TIER, "gpt-6.2-sol", 2, 10),
        ],
        "openrouter": [
            ("Budget", "openai/gpt-6-luna", 0.10, 0.50),
            ("Lower cost", "openai/gpt-6.1-terra", 1, 5),
            (DEFAULT_TIER, "openai/gpt-6.2-sol", 2, 10),
        ],
        "gemini": [
            ("Budget", "gemini-3.5-flash-lite", 0.30, 2.50),
            (DEFAULT_TIER, "gemini-helium", 1.50, 7.50),
            ("Premium", "gemini-4-carbon", 4, 20),
        ],
        "litellm": [],  # the proxy decides which models it serves
    }


ABOVE_THE_CAP = [
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-mythos-5",
    "gpt-6.3-astra",
    "openai/gpt-6.3-astra",
    "anthropic/claude-fable-5-2",
    "Claude-Fable-5-2",
    "openrouter:mythos",
    "vendor/astra_large",
    "fable",
    "gpt-6.3-astra@2026-11-01",  # any run of other characters splits a name
    "gpt-6.3-astra[1m]",
    "astra+beta",
    "gpt 6.3 astra",
]
WITHIN_THE_CAP = [
    "claude-opus-5-6",
    "claude-sonnet-5-6",
    "gpt-6.2-sol",
    "openai/gpt-6.2-sol",
    "gemini-4-carbon",
    "castrapolis",  # holds "astra", but not as a name part
    "fables-v2",
    "my-mythosx",
    "astral-1",
    "castrapolis@2026-11-01",
    "gpt-6.2-sol[1m]",
]


@pytest.mark.parametrize("model", ABOVE_THE_CAP)
def test_models_above_each_providers_opus_level_are_above_the_cap(model):
    assert above_model_cap(model)


@pytest.mark.parametrize("model", WITHIN_THE_CAP)
def test_other_models_are_within_the_cap(model):
    assert not above_model_cap(model)


def test_no_pick_and_no_default_is_above_the_cap():
    for picks in MODEL_PICKS.values():
        assert not any(above_model_cap(pick.model) for pick in picks)


CAP_MESSAGE = "The app supports models up to each provider's Opus level, and {} is above it."


@pytest.mark.parametrize("provider", ["anthropic", "openrouter", "litellm"])
def test_a_saved_model_above_the_cap_is_refused(tmp_path, provider):
    path = tmp_path / "config.toml"
    model = "anthropic/claude-fable-5-2" if provider != "anthropic" else "claude-fable-5-2"
    base_url = "https://proxy.example/v1" if provider == "litellm" else None
    save_config(AppConfig(provider, model, base_url), path)

    with pytest.raises(AEPError) as caught:
        load_config(env={}, path=path)

    assert str(caught.value) == CAP_MESSAGE.format(model)
    assert caught.value.hint == "Run `practice setup` to choose another model."


def test_aep_model_above_the_cap_is_refused(tmp_path):
    path = tmp_path / "config.toml"
    save_config(AppConfig("openai", "gpt-6.2-sol"), path)

    with pytest.raises(AEPError) as caught:
        load_config(env={"AEP_MODEL": "gpt-6.3-astra"}, path=path)

    assert str(caught.value) == CAP_MESSAGE.format("gpt-6.3-astra")
    assert caught.value.hint == "Unset AEP_MODEL, or set it to another model."


def test_only_setups_choices_say_untested():
    # Everywhere else the app names a provider, the label leaves "(untested)" out.
    assert set(RUNTIME_LABELS) == set(PROVIDERS)
    assert RUNTIME_LABELS["gemini"] == "Gemini"
    assert RUNTIME_LABELS["litellm"] == "LiteLLM proxy"
    for provider in PROVIDERS:
        assert "untested" not in RUNTIME_LABELS[provider]
        suffix = " (untested)" if provider in UNTESTED_PROVIDERS else ""
        assert PROVIDER_LABELS[provider] == RUNTIME_LABELS[provider] + suffix


def test_no_provider_anywhere_means_no_config():
    assert load_config(env={}) is None


def test_saved_config_loads_back(tmp_path):
    path = tmp_path / "config.toml"
    cfg = AppConfig("litellm", "my-model", "http://localhost:4000")
    save_config(cfg, path)
    assert load_config(env={}, path=path) == cfg


def test_save_creates_the_config_folder():
    save_config(AppConfig("anthropic", "claude-opus-5-5"))
    assert load_config(env={}) == AppConfig("anthropic", "claude-opus-5-5")


@pytest.mark.parametrize(
    ("saved", "env", "named"),
    [
        ("anthropic", {"AEP_BASE_URL": "https://proxy.example"}, []),
        ("litellm", {"AEP_BASE_URL": "https://proxy.example"}, ["AEP_BASE_URL"]),
        (
            "anthropic",
            {"AEP_PROVIDER": "litellm", "AEP_BASE_URL": "x"},
            ["AEP_PROVIDER", "AEP_BASE_URL"],
        ),
        ("litellm", {"AEP_PROVIDER": "openai", "AEP_BASE_URL": "x"}, ["AEP_PROVIDER"]),
        ("openai", {"AEP_MODEL": "m", "AEP_BASE_URL": ""}, ["AEP_MODEL"]),
    ],
)
def test_env_settings_name_aep_base_url_only_for_the_proxy(saved, env, named):
    assert env_settings(saved, env) == named


def test_env_overrides_config_file(tmp_path):
    path = tmp_path / "config.toml"
    save_config(AppConfig("litellm", "file-model", "http://localhost:4000"), path)
    env = {"AEP_MODEL": "env-model", "AEP_BASE_URL": "https://proxy.example"}
    assert load_config(env=env, path=path) == AppConfig(
        "litellm", "env-model", "https://proxy.example"
    )


def test_env_provider_overrides_the_file_and_brings_its_own_default_model(tmp_path):
    # The file's model and base URL belong to the file's provider, not to this one.
    path = tmp_path / "config.toml"
    save_config(AppConfig("litellm", "file-model", "http://localhost:4000"), path)
    assert load_config(env={"AEP_PROVIDER": "openai"}, path=path) == AppConfig(
        "openai", DEFAULT_MODELS["openai"]
    )


def test_env_alone_is_enough(tmp_path):
    env = {"AEP_PROVIDER": "openrouter", "AEP_MODEL": "openai/some-model"}
    cfg = load_config(env=env, path=tmp_path / "missing.toml")
    assert cfg == AppConfig("openrouter", "openai/some-model")


def test_model_falls_back_to_the_providers_default(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('provider = "anthropic"\n')
    assert load_config(env={}, path=path) == AppConfig("anthropic", DEFAULT_MODELS["anthropic"])


def test_empty_env_values_count_as_unset(tmp_path):
    # As a shell that sourced a copy of .env.example would set them.
    path = tmp_path / "config.toml"
    save_config(AppConfig("openai", "file-model"), path)
    env = {"AEP_PROVIDER": "", "AEP_MODEL": "", "AEP_BASE_URL": ""}
    assert load_config(env=env, path=path) == AppConfig("openai", "file-model")


def test_litellm_without_a_model_is_an_error(tmp_path):
    with pytest.raises(AEPError) as error:
        load_config(env={"AEP_PROVIDER": "litellm"}, path=tmp_path / "missing.toml")
    assert "model" in str(error.value) and "practice setup" in error.value.hint


@pytest.mark.parametrize(
    ("text", "env", "message"),
    [
        ("provider = ", {}, "isn't valid TOML"),
        (b"provider = '\xff'", {}, "isn't valid TOML"),
        ('provider = "cohere"\n', {}, "'cohere'"),
        ("provider = 5\n", {}, "provider"),
        ('provider = "anthropic"\nmodel = ["a"]\n', {}, "model"),
    ],
    ids=[
        "broken-toml",
        "not-utf8",
        "unknown-provider",
        "not-text",
        "model-not-text",
    ],
)
def test_a_bad_config_raises_with_the_setup_hint(tmp_path, text, env, message):
    path = tmp_path / "config.toml"
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text)
    with pytest.raises(AEPError) as error:
        load_config(env=env, path=path)
    assert message in str(error.value) and error.value.hint == SETUP_HINT


def test_an_unknown_env_provider_says_to_fix_the_variable(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('provider = "anthropic"\n')
    with pytest.raises(AEPError) as error:
        load_config(env={"AEP_PROVIDER": "fake"}, path=path)
    assert "'fake'" in str(error.value)
    assert error.value.hint == (
        "Unset AEP_PROVIDER, or set it to one of: anthropic, openai, openrouter, gemini, litellm."
    )


@pytest.mark.parametrize("provider", [p for p in PROVIDERS if p != "litellm"])
def test_only_the_litellm_proxy_has_a_base_url(tmp_path, provider):
    # Another provider's base URL is never used, so it isn't checked either.
    path = tmp_path / "config.toml"
    path.write_text(f'provider = "{provider}"\nbase_url = "http://proxy.example"\n')
    for env in ({}, {"AEP_BASE_URL": "ftp://other.example"}):
        assert load_config(env=env, path=path).base_url is None


def test_litellm_without_a_base_url_is_an_error(tmp_path):
    env = {"AEP_PROVIDER": "litellm", "AEP_MODEL": "my-model"}
    with pytest.raises(NotConfiguredError) as error:
        load_config(env=env, path=tmp_path / "missing.toml")
    assert "base URL" in str(error.value)
    assert error.value.hint == "Run `practice setup`, or set AEP_BASE_URL."


# --- The LiteLLM proxy's base URL, from the file or AEP_BASE_URL ---------------------------


def load_with_base_url(tmp_path, url: str, source: str):
    """load_config with the proxy's base URL in the config file or in AEP_BASE_URL."""
    path = tmp_path / "config.toml"
    if source == "file":
        path.write_text(f'provider = "litellm"\nmodel = "my-model"\nbase_url = "{url}"\n')
        return load_config(env={}, path=path)
    env = {"AEP_PROVIDER": "litellm", "AEP_MODEL": "my-model", "AEP_BASE_URL": url}
    return load_config(env=env, path=path)


@pytest.mark.parametrize("source", ["file", "env"])
@pytest.mark.parametrize(
    "url", ["ftp://proxy.example", "http://", "proxy.example:4000", "https://proxy.example:port"]
)
def test_a_malformed_base_url_is_refused(tmp_path, source, url):
    with pytest.raises(AEPError) as error:
        load_with_base_url(tmp_path, url, source)
    assert str(error.value) == "The base URL must start with http:// or https:// and name a host."
    assert error.value.hint == BASE_URL_HINT


@pytest.mark.parametrize("source", ["file", "env"])
@pytest.mark.parametrize(
    "url", ["http://proxy.example:4000", "http://192.168.1.20:4000/v1", "HTTP://Proxy.Example"]
)
def test_plain_http_to_another_machine_is_refused(tmp_path, source, url):
    # The key would cross the network in clear text.
    with pytest.raises(AEPError) as error:
        load_with_base_url(tmp_path, url, source)
    assert str(error.value) == "A LiteLLM proxy on another machine must use https://."
    assert error.value.hint == BASE_URL_HINT


@pytest.mark.parametrize("source", ["file", "env"])
@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:4000",
        "http://127.0.0.1:4000/v1",
        "http://[::1]:4000",
        "HTTP://LOCALHOST:4000",
        "https://proxy.example/v1",
    ],
)
def test_https_or_plain_http_on_this_machine_is_accepted(tmp_path, source, url):
    assert load_with_base_url(tmp_path, url, source).base_url == url


@pytest.mark.parametrize(
    ("url", "here"),
    [
        ("http://localhost:4000", True),
        ("https://127.0.0.1/v1", True),
        ("http://[::1]:4000", True),
        ("HTTP://LOCALHOST:4000", True),
        ("http://localhost.example:4000", False),
        ("https://proxy.example/v1", False),
        ("http://[::1", False),  # not a URL
    ],
)
def test_is_this_machine_names_only_the_loopback_hosts(url, here):
    assert is_this_machine(url) is here


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_config_file_is_private(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('provider = "openai"\n')
    path.chmod(0o644)  # an older file others could read
    save_config(AppConfig("anthropic", "claude-opus-5-5"), path)
    assert os.stat(path).st_mode & 0o077 == 0
    assert load_config(env={}, path=path) == AppConfig("anthropic", "claude-opus-5-5")


def test_save_leaves_no_temporary_files(tmp_path):
    path = tmp_path / "config.toml"
    save_config(AppConfig("anthropic", "claude-opus-5-5"), path)
    save_config(AppConfig("openai", "gpt-x"), path)
    assert [p.name for p in tmp_path.iterdir()] == ["config.toml"]


# --- The config reaches the app ----------------------------------------------------------


def test_build_context_loads_the_config_and_the_status_line_shows_the_model(fixture_content):
    ctx = build_context(FakeUI())
    with ctx.progress:
        assert ctx.config is None
        assert status_text(ctx).startswith("AI not set up · ")

    save_config(AppConfig("openai", "gpt-test-1"))
    ctx = build_context(FakeUI())
    with ctx.progress:
        assert ctx.config == AppConfig("openai", "gpt-test-1")
        assert status_text(ctx) == "gpt-test-1 · no exercise open"


def test_a_broken_config_fails_a_command_without_a_traceback(cli_env):
    config_path().parent.mkdir(parents=True)
    config_path().write_text("provider = [")
    r = CliRunner().invoke(app, ["stats"])
    assert r.exit_code == 1 and isinstance(r.exception, SystemExit)
    assert "isn't valid TOML" in r.output and "practice setup" in r.output
    assert "Traceback" not in r.output
