"""`practice setup`: provider, model, key, saved config and a test call.

The keys are made up and built by concatenation, so no key-shaped string sits in the source.
"""

import getpass
import io
import re
import sys

import pytest
from fakes import FakeUI
from rich.console import Console

from aep.ai.capabilities import DEFAULT_MODELS, DEFAULT_TIER, MODEL_PICKS
from aep.ai.keys import KEYRING_SERVICE
from aep.ai.redact import REDACTED
from aep.config import PROVIDER_LABELS, PROVIDERS, AppConfig, config_path, load_config
from aep.errors import AEPError, Cancelled
from aep.setup_flow import run_setup
from aep.ui import RichUI

KEY = "sk-ant-api03-" + "S" * 40
OTHER_KEY = "sk-ant-api03-" + "T" * 40
PROXY_KEY = "ProxyMasterValue" + "9" * 12  # no provider's shape: only registering catches it


def ok(cfg: AppConfig) -> str:
    return "OK"


def squeezed(text: str) -> str:
    """The text without colour codes, line breaks, spaces or box-drawing, so a wrapped or
    highlighted key is whole again."""
    return re.sub(r"\x1b\[[0-9;]*m|[\s\u2500-\u257f]", "", text)


def test_setup_stores_key_in_keychain_and_never_shows_it(ctx, memory_keyring):
    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])
    cfg = run_setup(ctx, test_call=lambda c: "OK")
    assert cfg == AppConfig("anthropic", DEFAULT_MODELS["anthropic"])
    assert memory_keyring.get_password("ai-engineer-path", "anthropic") == KEY
    assert KEY not in ctx.ui.text and KEY not in config_path().read_text()


def test_setup_saves_the_config_and_reports_the_connection(ctx):
    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])
    calls: list[AppConfig] = []

    def test_call(cfg: AppConfig) -> str:
        calls.append(cfg)
        assert load_config() == cfg  # saved before the test call
        return "OK"

    cfg = run_setup(ctx, test_call=test_call)

    assert calls == [cfg]
    assert f"✓ Connected to Claude (Anthropic) ({DEFAULT_MODELS['anthropic']})" in ctx.ui.text
    assert str(config_path()) in ctx.ui.text


def test_setup_asks_in_order_and_offers_the_model_picks(ctx):
    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])
    run_setup(ctx, test_call=ok)
    kinds = [kind for kind, _, _ in ctx.ui.asked]
    assert kinds == ["choose", "choose", "ask_secret"]
    assert ctx.ui.asked[1] == (
        "choose",
        "Which model?",
        [
            (
                "Budget: claude-haiku-5-5 ($0.10 / $0.50 per million tokens in / out;"
                " prompts up to 100K tokens)"
            ),
            "Default: claude-sonnet-5-6 ($2 / $10 per million tokens in / out)",
            (
                "Premium: claude-opus-5-6 ($4 / $20 per million tokens in / out;"
                " needs 30-day data retention, which standard accounts have)"
            ),
            "Another model (type its name)",
        ],
    )


@pytest.mark.parametrize("provider", ["anthropic", "openai", "openrouter", "gemini"])
def test_enter_takes_the_providers_default_pick(ctx, provider):
    ctx.ui = FakeUI(choices=[PROVIDERS.index(provider), None], secrets=[KEY])
    assert run_setup(ctx, test_call=ok) == AppConfig(provider, DEFAULT_MODELS[provider])
    options = ctx.ui.asked[1][2]
    assert len(options) == len(MODEL_PICKS[provider]) + 1  # and "Another model"
    # The provider question has no default; the model question preselects the Default pick.
    tiers = [pick.tier for pick in MODEL_PICKS[provider]]
    assert ctx.ui.defaults == [None, tiers.index(DEFAULT_TIER)]
    assert options[ctx.ui.defaults[1]].startswith(f"{DEFAULT_TIER}: {DEFAULT_MODELS[provider]} (")


def test_openai_and_openrouter_offer_a_lower_cost_pick_before_the_default(ctx):
    ctx.ui = FakeUI(choices=[PROVIDERS.index("openrouter"), 1], secrets=[KEY])
    assert run_setup(ctx, test_call=ok) == AppConfig("openrouter", "openai/gpt-6.1-terra")
    assert ctx.ui.asked[1][2][1:3] == [
        "Lower cost: openai/gpt-6.1-terra ($1 / $5 per million tokens in / out)",
        "Default: openai/gpt-6.2-sol ($2 / $10 per million tokens in / out)",
    ]


@pytest.mark.parametrize(
    ("pick", "model"),
    [(0, "gemini-3.5-flash-lite"), (2, "gemini-4-carbon")],
    ids=["budget", "premium"],
)
def test_setup_takes_the_model_picked(ctx, pick, model):
    ctx.ui = FakeUI(choices=[PROVIDERS.index("gemini"), pick], secrets=[KEY])
    assert run_setup(ctx, test_call=ok) == AppConfig("gemini", model) == load_config()
    assert ctx.ui.asked[1][2] == [
        "Budget: gemini-3.5-flash-lite ($0.30 / $2.50 per million tokens in / out)",
        "Default: gemini-helium ($1.50 / $7.50 per million tokens in / out)",
        "Premium: gemini-4-carbon ($4 / $20 per million tokens in / out; paid key only)",
        "Another model (type its name)",
    ]


def test_setup_labels_untested_providers(ctx):
    ctx.ui = FakeUI(choices=[PROVIDERS.index("gemini"), None], secrets=[KEY])
    cfg = run_setup(ctx, test_call=ok)
    kind, _, options = ctx.ui.asked[0]
    assert kind == "choose"
    assert options == [PROVIDER_LABELS[provider] for provider in PROVIDERS]
    assert "Gemini (untested)" in options and "LiteLLM proxy (untested)" in options
    assert cfg.provider == "gemini"
    # Once chosen, it goes by its name alone.
    assert ctx.ui.asked[2] == ("ask_secret", "Gemini API key (hidden as you type)", None)
    assert f"✓ Connected to Gemini ({DEFAULT_MODELS['gemini']})" in ctx.ui.text
    assert "(untested)" not in ctx.ui.text


ANOTHER_OPENAI_MODEL = len(MODEL_PICKS["openai"])  # the option after OpenAI's picks


def test_setup_takes_the_model_typed(ctx):
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("openai"), ANOTHER_OPENAI_MODEL],
        texts=["  gpt-test-1  "],
        secrets=[KEY],
    )
    assert run_setup(ctx, test_call=ok) == AppConfig("openai", "gpt-test-1")
    assert load_config() == AppConfig("openai", "gpt-test-1")
    assert ctx.ui.asked[1][2][-1] == "Another model (type its name)"
    assert ctx.ui.asked[2] == ("ask_text", f"Model (Enter for {DEFAULT_MODELS['openai']})", None)


@pytest.mark.parametrize(
    ("provider", "above"),
    [
        ("openai", "gpt-6.3-astra"),
        ("openrouter", "openai/gpt-6.3-astra"),
        ("anthropic", "claude-fable-5-2"),
        ("anthropic", "claude-mythos-5"),
    ],
)
def test_a_typed_model_above_the_cap_is_refused_and_asked_again(ctx, provider, above):
    """Models up to each provider's Opus level are allowed; the app refuses the ones above."""
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index(provider), len(MODEL_PICKS[provider])],
        texts=[above, "some-other-model"],
        secrets=[KEY],
    )
    assert run_setup(ctx, test_call=ok) == AppConfig(provider, "some-other-model")
    assert [kind for kind, _, _ in ctx.ui.asked].count("ask_text") == 2
    assert (
        f"The app supports models up to each provider's Opus level, and {above} is above it."
        " Enter another model name."
    ) in " ".join(ctx.ui.text.split())


def test_a_litellm_model_above_the_cap_is_refused_too(ctx, memory_keyring):
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("litellm")],
        texts=["anthropic/claude-fable-5-2", "my-model", "https://proxy.example/v1"],
        secrets=[PROXY_KEY],
    )
    assert run_setup(ctx, test_call=ok).model == "my-model"
    assert "anthropic/claude-fable-5-2 is above it" in " ".join(ctx.ui.text.split())


def test_enter_at_the_typed_model_still_takes_the_default(ctx):
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("openai"), ANOTHER_OPENAI_MODEL], texts=[""], secrets=[KEY]
    )
    assert run_setup(ctx, test_call=ok) == AppConfig("openai", DEFAULT_MODELS["openai"])


# --- LiteLLM proxy: a model and a base URL are required -----------------------------------


def test_litellm_asks_again_for_a_model_and_a_valid_base_url(ctx, memory_keyring):
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("litellm")],
        texts=["", "my-model", "", "ftp://proxy.example", "http://", "https://proxy.example/v1"],
        secrets=[PROXY_KEY],
    )
    cfg = run_setup(ctx, test_call=ok)

    assert cfg == AppConfig("litellm", "my-model", "https://proxy.example/v1")
    assert load_config() == cfg
    assert ctx.ui.asked[1] == ("ask_text", "Model, as your proxy names it", None)  # no picks
    assert memory_keyring.get_password(KEYRING_SERVICE, "litellm") == PROXY_KEY
    assert ctx.ui.text.count("must start with http:// or https://") == 3
    assert "must use https://" not in ctx.ui.text


REMOTE_HTTP = (
    "A LiteLLM proxy on another machine must use https://, so the key isn't sent in clear text."
)


@pytest.mark.parametrize("url", ["http://proxy.example:4000", "http://192.168.1.20:4000"])
def test_litellm_refuses_plain_http_to_another_machine_and_asks_again(ctx, url):
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("litellm")],
        texts=["my-model", url, "https://proxy.example:4000"],
        secrets=[PROXY_KEY],
    )
    assert run_setup(ctx, test_call=ok).base_url == "https://proxy.example:4000"
    assert ctx.ui.text.count(REMOTE_HTTP) == 1
    assert load_config().base_url == "https://proxy.example:4000"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:4000",
        "http://127.0.0.1:4000",
        "http://[::1]:4000",
        "HTTP://LOCALHOST:4000",
        "https://proxy.example:4000",
    ],
)
def test_litellm_takes_https_or_plain_http_on_this_machine(ctx, url):
    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("litellm")], texts=["my-model", url], secrets=[PROXY_KEY]
    )
    assert run_setup(ctx, test_call=ok).base_url == url
    assert "must use https://" not in ctx.ui.text


def test_other_providers_have_no_base_url(ctx):
    ctx.ui = FakeUI(choices=[PROVIDERS.index("openrouter"), None], secrets=[KEY])
    cfg = run_setup(ctx, test_call=ok)
    assert cfg.base_url is None
    assert "base_url" not in config_path().read_text()


# --- Settings in the environment override the saved ones -----------------------------------


ONE_OVERRIDE = "is set in your environment, so it overrides what was just saved."
OVERRIDES = "are set in your environment, so they override what was just saved."


@pytest.mark.parametrize(
    ("env", "note"),
    [
        ({"AEP_MODEL": "env-model"}, f"Note: AEP_MODEL {ONE_OVERRIDE}"),
        # AEP_BASE_URL counts only for the LiteLLM proxy.
        (
            {"AEP_PROVIDER": "openai", "AEP_MODEL": "", "AEP_BASE_URL": "http://localhost:1"},
            f"Note: AEP_PROVIDER {ONE_OVERRIDE}",
        ),
        (
            {"AEP_BASE_URL": "x", "AEP_MODEL": "m", "AEP_PROVIDER": "openai"},
            f"Note: AEP_PROVIDER and AEP_MODEL {OVERRIDES}",
        ),
        (
            {"AEP_BASE_URL": "x", "AEP_MODEL": "m", "AEP_PROVIDER": "litellm"},
            f"Note: AEP_PROVIDER, AEP_MODEL and AEP_BASE_URL {OVERRIDES}",
        ),
    ],
    ids=[
        "one",
        "an-empty-one-and-a-base-url-for-openai",
        "two-for-openai",
        "all-three-for-the-proxy",
    ],
)
def test_setup_ends_by_naming_the_environment_settings_that_override_it(
    ctx, monkeypatch, env, note
):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])

    run_setup(ctx, test_call=ok)

    assert " ".join(ctx.ui.output[-1].split()) == note  # as one line, however it wrapped


def test_without_environment_settings_setup_adds_no_note(ctx, monkeypatch):
    monkeypatch.setenv("AEP_MODEL", "")  # empty counts as unset, as load_config has it
    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])
    run_setup(ctx, test_call=ok)
    assert "Note:" not in ctx.ui.text
    assert ctx.ui.output[-1].startswith("✓ Connected")


# --- A key that is already set ------------------------------------------------------------


def test_an_existing_key_is_kept_unless_the_learner_replaces_it(ctx, memory_keyring):
    memory_keyring.set_password(KEYRING_SERVICE, "anthropic", KEY)
    ctx.ui = FakeUI(choices=[0, None], confirms=[False])

    run_setup(ctx, test_call=ok)

    assert "A key is already set (from keychain)." in ctx.ui.text
    assert ("confirm", "Replace it?", None) in ctx.ui.asked
    assert not [kind for kind, _, _ in ctx.ui.asked if kind == "ask_secret"]
    assert memory_keyring.get_password(KEYRING_SERVICE, "anthropic") == KEY
    assert KEY not in ctx.ui.text and KEY not in config_path().read_text()


def test_an_existing_key_can_be_replaced(ctx, memory_keyring):
    memory_keyring.set_password(KEYRING_SERVICE, "anthropic", KEY)
    ctx.ui = FakeUI(choices=[0, None], confirms=[True], secrets=[OTHER_KEY])

    run_setup(ctx, test_call=ok)

    assert memory_keyring.get_password(KEYRING_SERVICE, "anthropic") == OTHER_KEY
    assert KEY not in ctx.ui.text and OTHER_KEY not in ctx.ui.text


@pytest.mark.parametrize("source", ["env", ".env"])
def test_the_source_of_an_existing_key_is_named(ctx, tmp_path, monkeypatch, source):
    if source == "env":
        monkeypatch.setenv("OPENAI_API_KEY", KEY)
    else:
        (tmp_path / ".env").write_text(f"OPENAI_API_KEY={KEY}\n")
    ctx.ui = FakeUI(choices=[PROVIDERS.index("openai"), None], confirms=[False])

    run_setup(ctx, test_call=ok)

    assert f"A key is already set (from {source})." in ctx.ui.text
    assert KEY not in ctx.ui.text


# --- Cancelling and failures --------------------------------------------------------------


@pytest.mark.parametrize("answer", ["", "   "])
def test_an_empty_key_cancels_setup_and_saves_nothing(ctx, memory_keyring, answer):
    ctx.ui = FakeUI(choices=[0, None], secrets=[answer])
    calls: list[AppConfig] = []

    with pytest.raises(Cancelled):
        run_setup(ctx, test_call=calls.append)

    assert not config_path().exists()
    assert memory_keyring.passwords == {} and calls == []


def test_a_keychain_failure_stops_setup_before_saving(ctx, memory_keyring):
    memory_keyring.error = RuntimeError("no keychain here")
    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])

    with pytest.raises(AEPError) as error:
        run_setup(ctx, test_call=ok)

    assert error.value.hint == "Set ANTHROPIC_API_KEY in your environment or .env instead."
    assert not config_path().exists()


def test_a_failed_test_call_shows_the_error_and_keeps_the_config(ctx):
    def fail(cfg: AppConfig) -> str:
        raise AEPError(f"The key {KEY} was rejected.", hint="Check it, then run setup again.")

    ctx.ui = FakeUI(choices=[0, None], secrets=[KEY])
    cfg = run_setup(ctx, test_call=fail)

    assert cfg == AppConfig("anthropic", DEFAULT_MODELS["anthropic"]) == load_config()
    assert f"The key {REDACTED} was rejected." in ctx.ui.text
    assert "Check it, then run setup again." in ctx.ui.text
    assert "Connected" not in ctx.ui.text and KEY not in ctx.ui.text


def test_an_unexpected_test_call_error_is_shown_redacted(ctx):
    def fail(cfg: AppConfig) -> str:
        raise RuntimeError(f"401 for {PROXY_KEY}")

    ctx.ui = FakeUI(
        choices=[PROVIDERS.index("litellm")],
        texts=["my-model", "http://localhost:4000"],
        secrets=[PROXY_KEY],
    )
    run_setup(ctx, test_call=fail)

    assert f"Test call failed: 401 for {REDACTED}" in ctx.ui.text
    assert PROXY_KEY not in ctx.ui.text


# --- On a real terminal -------------------------------------------------------------------


@pytest.mark.parametrize("existing", [False, True], ids=["new-key", "key-already-set"])
def test_setup_on_a_narrow_terminal_never_shows_the_key(ctx, memory_keyring, monkeypatch, existing):
    if existing:
        memory_keyring.set_password(KEYRING_SERVICE, "litellm", PROXY_KEY)
    answers = "5\nmy-model\nhttps://proxy.example:4000\n" + ("n\n" if existing else "")
    monkeypatch.setattr(sys, "stdin", io.StringIO(answers))
    monkeypatch.setattr(getpass, "getpass", lambda prompt: PROXY_KEY)
    out = io.StringIO()
    ctx.ui = RichUI(Console(file=out, force_terminal=True, width=40))

    def fail(cfg: AppConfig) -> str:
        raise AEPError(f"The proxy refused {PROXY_KEY}", hint=f"Not {PROXY_KEY}")

    cfg = run_setup(ctx, test_call=fail)

    assert cfg == AppConfig("litellm", "my-model", "https://proxy.example:4000")
    assert memory_keyring.get_password(KEYRING_SERVICE, "litellm") == PROXY_KEY
    assert PROXY_KEY not in squeezed(out.getvalue())
    assert squeezed(out.getvalue()).count(REDACTED) == 2
    assert PROXY_KEY not in config_path().read_text()
