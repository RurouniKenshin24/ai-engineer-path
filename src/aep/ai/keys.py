"""API keys: looked up in the OS keychain, then the environment, then .env in the repo root.

A key is never printed, logged or written to the config file. Every key this module finds
or stores is registered with redact, so it is taken out of anything shown from then on,
whatever its shape.
"""

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

import keyring
import keyring.errors

from aep.ai.redact import register_secret
from aep.errors import AEPError
from aep.paths import repo_root

KEY_ENV_VARS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "litellm": "LITELLM_API_KEY",
}
KEYRING_SERVICE = "ai-engineer-path"
KeySource = Literal["keychain", "env", ".env"]

# What keyring raises when the keychain is locked, missing or refuses: NoKeyringError is
# both, and some backends raise a bare RuntimeError.
_KEYRING_ERRORS = (keyring.errors.KeyringError, RuntimeError)
_KEYCHAIN_FAILED = "Couldn't use the system keychain."

_DOTENV_NAME = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*")
_DOTENV_COMMENT = re.compile(r"(?:^|\s)#")  # a "#" inside a bare value, as in a#b, stays


def dotenv_path() -> Path:
    return repo_root() / ".env"


def read_dotenv(path: Path) -> dict[str, str]:
    """The NAME=value pairs in a .env file; empty if there is no file to read.

    Takes an optional "export " before the name, strips quotes around the value and a
    comment after it, and skips blank lines, comment lines and lines it can't read. A later
    line wins.
    """
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        match = _DOTENV_NAME.match(line)
        if match is None:
            continue  # blank, a comment, or not NAME=value
        value = _dotenv_value(line[match.end() :])
        if value is not None:
            values[match[1]] = value
    return values


def _dotenv_value(text: str) -> str | None:
    """What follows "NAME=": the value, or None if a quote is left open or text follows it."""
    if text[:1] not in ("'", '"'):
        return _DOTENV_COMMENT.split(text, maxsplit=1)[0].strip()
    end = text.find(text[0], 1)
    if end == -1:
        return None
    after = text[end + 1 :].strip()
    return text[1:end] if not after or after.startswith("#") else None


def find_key(
    provider: str, *, env: Mapping[str, str] = os.environ, dotenv_path: Path | None = None
) -> tuple[str, KeySource] | None:
    """The provider's key and where it was found, or None.

    A keychain that fails counts as one without the key. Empty values count as unset.
    """
    found = _look_up(provider, env, dotenv_path)
    if found is not None:
        register_secret(found[0])
    return found


def store_key(provider: str, key: str) -> None:
    """Put the key in the OS keychain, replacing the one there."""
    register_secret(key)
    try:
        keyring.set_password(KEYRING_SERVICE, provider, key)
    except _KEYRING_ERRORS as error:
        name = KEY_ENV_VARS.get(provider)
        hint = (
            f"Set {name} in your environment or .env instead."
            if name
            else "Unlock your system keychain, then try again."
        )
        raise AEPError(_KEYCHAIN_FAILED, hint=hint) from error


def delete_key(provider: str) -> None:
    """Take the provider's key out of the OS keychain, if it is there."""
    try:
        if keyring.get_password(KEYRING_SERVICE, provider) is not None:
            keyring.delete_password(KEYRING_SERVICE, provider)
    except _KEYRING_ERRORS as error:
        raise AEPError(
            _KEYCHAIN_FAILED,
            hint=f"Remove the {KEYRING_SERVICE!r} entry for {provider} in your keychain app.",
        ) from error


def _look_up(
    provider: str, env: Mapping[str, str], path: Path | None
) -> tuple[str, KeySource] | None:
    try:
        key = keyring.get_password(KEYRING_SERVICE, provider)
    except _KEYRING_ERRORS:
        key = None
    if key:
        return key, "keychain"
    name = KEY_ENV_VARS.get(provider)
    if name is None:  # a provider only tests use: the keychain is the only place
        return None
    if env.get(name):
        return env[name], "env"
    # dotenv_path() is looked up now, not bound at import, so tests can point it elsewhere.
    key = read_dotenv(path if path is not None else dotenv_path()).get(name)
    return (key, ".env") if key else None
