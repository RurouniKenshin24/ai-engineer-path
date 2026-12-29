"""`practice setup`: choose a provider and model, store the key, save the config, test it.

The key is read with hidden input and goes only to the keychain. It is never shown,
echoed or written to the config file.
"""

from collections.abc import Callable

from aep import render
from aep.ai.base import AIRequest, Message, complete
from aep.ai.capabilities import DEFAULT_MODELS, MODEL_PICKS, ModelPick, above_model_cap
from aep.ai.factory import get_provider
from aep.ai.keys import find_key, store_key
from aep.app import AppContext
from aep.config import (
    PROVIDER_LABELS,
    PROVIDERS,
    RUNTIME_LABELS,
    AppConfig,
    base_url_problem,
    config_path,
    env_settings,
    save_config,
)
from aep.errors import AEPError, Cancelled
from aep.ui import UI

ANOTHER_MODEL = "Another model (type its name)"  # the last option after a provider's picks


def run_setup(ctx: AppContext, *, test_call: Callable[[AppConfig], str]) -> AppConfig:
    """Ask for the provider, the model, the base URL (LiteLLM proxy only) and the key; save
    the config; then try it with test_call.

    An empty key cancels setup before anything is saved. A failed test call is shown and the
    saved config is still returned, so the learner can fix the key and run setup again.
    Setup ends with a note naming any AEP_ variable that overrides what it saved.
    """
    ui = ctx.ui
    labels = [PROVIDER_LABELS.get(provider, provider) for provider in PROVIDERS]
    provider = PROVIDERS[ui.choose("Which AI provider?", labels)]
    label = RUNTIME_LABELS.get(provider, provider)  # "(untested)" was in the choice
    model = _ask_model(ui, provider)
    base_url = _ask_base_url(ui) if provider == "litellm" else None
    _set_key(ui, provider, label)

    cfg = AppConfig(provider, model, base_url)
    save_config(cfg)
    ui.show(render.config_saved(config_path()))
    try:
        with ui.busy(f"Testing {label}…"):
            test_call(cfg)
    except AEPError as error:
        ui.show(render.error(error))
    except Exception as error:  # noqa: BLE001 - whatever the SDK raised: show it, keep the config
        ui.show(render.call_failed(error))
    else:
        ui.show(render.connected(label, model))
    overrides = env_settings(cfg.provider)
    if overrides:
        ui.show(render.env_overrides(overrides))
    return cfg


def default_test_call(cfg: AppConfig) -> str:
    """The smallest real call: it shows the key, the model and the address work."""
    request = AIRequest(system="Reply with OK.", messages=(Message("user", "ping"),), max_tokens=16)
    return complete(get_provider(cfg), request).text


def _ask_model(ui: UI, provider: str) -> str:
    """One of the provider's picks, the default preselected, or a model name typed in. A
    LiteLLM proxy has no picks, so its model is always typed. A typed model above the app's
    cap is refused, saying why, and asked for again."""
    picks = MODEL_PICKS[provider]
    default = DEFAULT_MODELS[provider]
    if picks:
        models = [pick.model for pick in picks]
        options = [_pick_label(pick) for pick in picks] + [ANOTHER_MODEL]
        chosen = ui.choose("Which model?", options, default=models.index(default))
        if chosen < len(models):
            return models[chosen]
    prompt = f"Model (Enter for {default})" if default else "Model, as your proxy names it"
    while True:
        model = ui.ask_text(prompt).strip() or default
        if not model:
            ui.show(render.model_needed())
        elif above_model_cap(model):
            ui.show(render.model_above_cap(model))
        else:
            return model


def _pick_label(pick: ModelPick) -> str:
    """For example "Default: claude-sonnet-5-6 ($2 / $10 per million tokens in / out)"."""
    prices = f"{_dollars(pick.input_price)} / {_dollars(pick.output_price)}"
    note = f"; {pick.note}" if pick.note else ""
    return f"{pick.tier}: {pick.model} ({prices} per million tokens in / out{note})"


def _dollars(amount: float) -> str:
    """$2, or $0.10 when there are cents."""
    return f"${amount:.0f}" if amount == int(amount) else f"${amount:.2f}"


def _ask_base_url(ui: UI) -> str:
    """A base URL load_config will take: asked again until it is one."""
    while True:
        url = ui.ask_text("Proxy base URL, for example http://localhost:4000").strip()
        problem = base_url_problem(url)
        if problem is None:
            return url
        ui.show(render.bad_base_url() if problem == "malformed" else render.remote_http_refused())


def _set_key(ui: UI, provider: str, label: str) -> None:
    """Keep the key already set, if the learner wants to, or store a new one."""
    found = find_key(provider)
    if found is not None:
        ui.show(render.key_already_set(found[1]))
        if not ui.confirm("Replace it?", default=False):
            return
    key = ui.ask_secret(f"{label} API key (hidden as you type)").strip()
    if not key:
        raise Cancelled("No key entered, so setup stopped. Nothing was saved.")
    store_key(provider, key)
    ui.show(render.key_stored())
