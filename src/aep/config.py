"""The AI provider and model, kept in config.toml in the user config folder.

AEP_PROVIDER, AEP_MODEL and AEP_BASE_URL override what the file says. The file never holds
a key: keys live in the keychain, the environment or .env (see ai/keys.py).
"""

import os
import tempfile
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import tomli_w

from aep.ai.capabilities import DEFAULT_MODELS, above_model_cap, model_cap_message
from aep.errors import AEPError, NotConfiguredError
from aep.paths import config_dir

PROVIDERS: tuple[str, ...] = ("anthropic", "openai", "openrouter", "gemini", "litellm")
UNTESTED_PROVIDERS = frozenset({"gemini", "litellm"})
# How the app names each provider once it is chosen: in errors, notes and setup's prompts.
RUNTIME_LABELS = {
    "anthropic": "Claude (Anthropic)",
    "openai": "OpenAI",
    "openrouter": "OpenRouter",
    "gemini": "Gemini",
    "litellm": "LiteLLM proxy",
}
# The choices in `practice setup`, where the untested providers say so.
PROVIDER_LABELS = {
    name: f"{label} (untested)" if name in UNTESTED_PROVIDERS else label
    for name, label in RUNTIME_LABELS.items()
}

_ENV_SETTINGS = ("AEP_PROVIDER", "AEP_MODEL", "AEP_BASE_URL")  # in load_config's order
# Plain http:// may reach a LiteLLM proxy only on these hosts: anywhere else the key would
# cross the network in clear text.
_THIS_MACHINE = frozenset({"localhost", "127.0.0.1", "::1"})

_FIELDS = ("provider", "model", "base_url")
_REWRITE_HINT = "Run `practice setup` to write it again."
_BAD_BASE_URL = "The base URL must start with http:// or https:// and name a host."
_REMOTE_HTTP = "A LiteLLM proxy on another machine must use https://."
_BASE_URL_HINT = "Change the base URL, or run `practice setup`."


@dataclass(frozen=True)
class AppConfig:
    provider: str
    model: str
    base_url: str | None = None  # the LiteLLM proxy's address


def config_path() -> Path:
    return config_dir() / "config.toml"


def load_config(
    *, env: Mapping[str, str] = os.environ, path: Path | None = None
) -> AppConfig | None:
    """The file's settings with the environment's on top; None if neither names a provider.

    The file's model and base URL count only for the file's own provider. Empty variables
    count as unset. Only the LiteLLM proxy has a base URL: for any other provider it is None.

    Raises AEPError for a file that doesn't parse, an unknown provider, a model above the app's
    cap (see capabilities.above_model_cap) or a base URL the proxy can't be reached at safely
    (see base_url_problem), and NotConfiguredError when there is no model (only the LiteLLM
    proxy has no default) or the proxy has no base URL.
    """
    path = path or config_path()
    stored = _read(path)
    provider = env.get("AEP_PROVIDER") or stored.get("provider")
    if not provider:
        return None
    if provider not in PROVIDERS:
        source, hint = str(path), _REWRITE_HINT
        if env.get("AEP_PROVIDER"):  # rewriting the file wouldn't change this
            source = "AEP_PROVIDER"
            hint = f"Unset AEP_PROVIDER, or set it to one of: {', '.join(PROVIDERS)}."
        raise AEPError(
            f"Unknown AI provider {provider!r} in {source}. Known: {', '.join(PROVIDERS)}.",
            hint=hint,
        )
    if provider != stored.get("provider"):
        stored = {}
    model = env.get("AEP_MODEL") or stored.get("model") or DEFAULT_MODELS[provider]
    if not model:
        raise NotConfiguredError(
            f"No model is set for the {provider} provider.",
            hint="Run `practice setup` to choose one, or set AEP_MODEL.",
        )
    if above_model_cap(model):
        hint = "Run `practice setup` to choose another model."
        if env.get("AEP_MODEL"):  # rewriting the file wouldn't change this
            hint = "Unset AEP_MODEL, or set it to another model."
        raise AEPError(model_cap_message(model), hint=hint)
    base_url = None
    if provider == "litellm":  # no other provider's key may go anywhere but its own API
        base_url = env.get("AEP_BASE_URL") or stored.get("base_url")
        if not base_url:
            raise NotConfiguredError(
                "No base URL is set for the litellm provider.",
                hint="Run `practice setup`, or set AEP_BASE_URL.",
            )
        problem = base_url_problem(base_url)
        if problem is not None:
            message = _BAD_BASE_URL if problem == "malformed" else _REMOTE_HTTP
            raise AEPError(message, hint=_BASE_URL_HINT)
    return AppConfig(provider, model, base_url)


def base_url_problem(url: str) -> Literal["malformed", "remote_http"] | None:
    """Why the LiteLLM proxy's base URL can't be used, or None if it can.

    It must be an http:// or https:// address with a host, and plain http:// only to this
    machine.
    """
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError for a port that isn't a number
    except ValueError:
        return "malformed"
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "malformed"
    if parts.scheme == "http" and not is_this_machine(url):
        return "remote_http"
    return None


def is_this_machine(url: str) -> bool:
    """Whether the URL's host is this machine: localhost, 127.0.0.1 or ::1."""
    try:
        return urlsplit(url).hostname in _THIS_MACHINE
    except ValueError:
        return False


def env_settings(provider: str, env: Mapping[str, str] = os.environ) -> list[str]:
    """The AEP_ variables set in the environment that override settings saved for provider.

    Empty ones count as unset, as in load_config. AEP_BASE_URL counts only when the provider
    in use, AEP_PROVIDER's or the saved one, is the LiteLLM proxy: no other has a base URL.
    """
    in_use = env.get("AEP_PROVIDER") or provider
    return [
        name
        for name in _ENV_SETTINGS
        if env.get(name) and (name != "AEP_BASE_URL" or in_use == "litellm")
    ]


def save_config(cfg: AppConfig, path: Path | None = None) -> None:
    """Write the config where only its owner can read it (mode 0o600)."""
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"provider": cfg.provider, "model": cfg.model}
    if cfg.base_url:
        data["base_url"] = cfg.base_url
    # mkstemp creates the file with mode 0o600, and the rename puts it in place whole: no
    # one else can read it at any moment, an older file's looser mode doesn't carry over,
    # and a failed write leaves the old config as it was.
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".toml")
    try:
        with os.fdopen(fd, "wb") as file:
            tomli_w.dump(data, file)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _read(path: Path) -> dict[str, str]:
    """The settings in the file; empty when there is no file."""
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise AEPError(f"The config file isn't valid TOML: {path}", hint=_REWRITE_HINT) from None
    except OSError as error:
        raise AEPError(
            f"Couldn't read the config file ({error.strerror}): {path}", hint=_REWRITE_HINT
        ) from None
    for name in _FIELDS:
        if name in data and not isinstance(data[name], str):
            raise AEPError(f"The config file's {name} must be text: {path}", hint=_REWRITE_HINT)
    return {name: data[name] for name in _FIELDS if name in data}
