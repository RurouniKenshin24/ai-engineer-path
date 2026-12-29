"""Key lookup and storage, against conftest's in-memory keychain and a .env in tmp_path.

The keys are made up and built by concatenation, so no key-shaped string sits in the source.
"""

import os
from pathlib import Path

import keyring
import pytest
from fakes import MemoryKeyring
from keyring.errors import KeyringLocked, NoKeyringError, PasswordSetError

from aep.ai import keys
from aep.ai.keys import (
    KEY_ENV_VARS,
    KEYRING_SERVICE,
    delete_key,
    find_key,
    read_dotenv,
    store_key,
)
from aep.ai.redact import REDACTED, redact
from aep.config import PROVIDERS
from aep.errors import AEPError
from aep.paths import repo_root

KEYCHAIN_KEY = "sk-ant-api03-" + "k" * 40
ENV_KEY = "sk-ant-api03-" + "e" * 40
DOTENV_KEY = "sk-ant-api03-" + "d" * 40
REAL_DOTENV_PATH = keys.dotenv_path  # taken at import, before conftest's isolated_env swaps it


def test_every_provider_has_an_env_var():
    assert set(KEY_ENV_VARS) == set(PROVIDERS)
    assert KEY_ENV_VARS["anthropic"] == "ANTHROPIC_API_KEY"
    assert KEYRING_SERVICE == "ai-engineer-path"


def test_tests_never_see_the_real_keychain_or_dotenv(tmp_path):
    assert isinstance(keyring.get_keyring(), MemoryKeyring)
    assert keys.dotenv_path() == tmp_path / ".env" != repo_root() / ".env"


# The environment is read into names first: pytest shows the arguments of a failing call,
# and os.environ's repr would print every variable.
def test_tests_never_see_real_keys_in_the_environment():
    backend = os.environ.get("PYTHON_KEYRING_BACKEND")
    key_names = [name for name in os.environ if name.endswith("_API_KEY")]
    assert backend == "keyring.backends.null.Keyring"
    assert key_names == []


_LIVE_ISOLATION_TESTS = """
import os

import keyring.core
import pytest
from fakes import MemoryKeyring

from aep.ai import keys


def read_env():
    names = ("SENTINEL_API_KEY", "PYTHON_KEYRING_BACKEND", "AEP_DATA_DIR", "AEP_WORKSPACE_DIR")
    return tuple(os.environ.get(name) for name in names)


@pytest.mark.live
def test_live(tmp_path):
    sentinel, backend, data, workspace = read_env()
    assert sentinel == "kept"
    assert backend == "keyring.backends.fail.Keyring"
    assert keys.dotenv_path.__name__ == "dotenv_path"  # not swapped for tmp_path's
    assert not isinstance(keyring.core._keyring_backend, MemoryKeyring)
    assert (data, workspace) == (str(tmp_path / "data"), str(tmp_path / "workspace"))


def test_normal(tmp_path):
    sentinel, backend, data, workspace = read_env()
    assert sentinel is None
    assert backend == "keyring.backends.null.Keyring"
    assert keys.dotenv_path() == tmp_path / ".env"
    assert isinstance(keyring.core._keyring_backend, MemoryKeyring)
    assert (data, workspace) == (str(tmp_path / "data"), str(tmp_path / "workspace"))
"""


def test_live_tests_keep_the_real_key_sources_and_nothing_else(pytester, monkeypatch):
    """A live test needs a real key, so conftest leaves the keychain, the
    *_API_KEY variables and .env alone for it; its data and workspace stay in tmp_path.

    A child pytest runs a copy of conftest. Its key variable is a made-up one and its keyring
    backend is keyring's always-failing one, so nothing there can reach a real key.
    """
    here = Path(__file__).parent
    pytester.makeconftest((here / "conftest.py").read_text())
    pytester.makepyfile(fakes=(here / "fakes.py").read_text())
    pytester.makeini("[pytest]\nmarkers =\n    live: real provider calls; opt-in\n")
    pytester.makepyfile(test_isolation=_LIVE_ISOLATION_TESTS)
    monkeypatch.setenv("SENTINEL_API_KEY", "kept")
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.fail.Keyring")

    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")

    result.assert_outcomes(passed=2)


def test_dotenv_is_in_the_repo_root(monkeypatch, tmp_path):
    monkeypatch.setenv("AEP_HOME", str(tmp_path / "repo"))
    assert REAL_DOTENV_PATH() == tmp_path / "repo" / ".env"


def test_key_lookup_order(memory_keyring, tmp_path, monkeypatch):
    assert find_key("anthropic") is None

    (tmp_path / ".env").write_text(f"ANTHROPIC_API_KEY={DOTENV_KEY}\n")
    assert find_key("anthropic") == (DOTENV_KEY, ".env")

    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    assert find_key("anthropic") == (ENV_KEY, "env")

    store_key("anthropic", KEYCHAIN_KEY)
    assert find_key("anthropic") == (KEYCHAIN_KEY, "keychain")
    assert memory_keyring.get_password(KEYRING_SERVICE, "anthropic") == KEYCHAIN_KEY


def test_find_key_takes_env_and_dotenv_path_arguments(tmp_path):
    other = tmp_path / "other.env"
    other.write_text(f"OPENAI_API_KEY={DOTENV_KEY}\n")
    assert find_key("openai", env={}, dotenv_path=other) == (DOTENV_KEY, ".env")
    assert find_key("openai", env={"OPENAI_API_KEY": ENV_KEY}, dotenv_path=other) == (
        ENV_KEY,
        "env",
    )


def test_keys_are_per_provider(memory_keyring):
    store_key("openai", KEYCHAIN_KEY)
    assert find_key("anthropic") is None
    assert find_key("openai") == (KEYCHAIN_KEY, "keychain")


def test_empty_values_are_not_keys(tmp_path, monkeypatch):
    # .env.example's lines, copied as they are
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert find_key("anthropic") is None


@pytest.mark.parametrize("error", [KeyringLocked("locked"), NoKeyringError("none"), RuntimeError()])
def test_keyring_failure_falls_back_to_env(memory_keyring, monkeypatch, error):
    memory_keyring.error = error
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    assert find_key("anthropic") == (ENV_KEY, "env")


def test_keyring_failure_with_no_other_key_finds_none(memory_keyring):
    memory_keyring.error = KeyringLocked("locked")
    assert find_key("anthropic") is None


def test_a_provider_without_an_env_var_is_looked_up_in_the_keychain_only(tmp_path):
    (tmp_path / ".env").write_text(f"FAKE_API_KEY={DOTENV_KEY}\n")
    assert find_key("fake", env={"FAKE_API_KEY": ENV_KEY}) is None
    store_key("fake", KEYCHAIN_KEY)
    assert find_key("fake") == (KEYCHAIN_KEY, "keychain")


@pytest.mark.parametrize("source", ["keychain", "env", ".env"])
def test_found_key_is_registered_for_redaction(memory_keyring, tmp_path, monkeypatch, source):
    key = "ProxyMasterValue" + "7" * 12  # no provider's shape: only registering catches it
    assert redact(f"auth failed: {key}") == f"auth failed: {key}"
    if source == "keychain":
        memory_keyring.set_password(KEYRING_SERVICE, "litellm", key)
    elif source == "env":
        monkeypatch.setenv("LITELLM_API_KEY", key)
    else:
        (tmp_path / ".env").write_text(f"LITELLM_API_KEY={key}\n")

    assert find_key("litellm") == (key, source)
    assert redact(f"auth failed: {key}") == f"auth failed: {REDACTED}"


def test_store_key_registers_the_key_for_redaction():
    key = "ProxyMasterValue" + "8" * 12
    store_key("litellm", key)
    assert redact(key) == REDACTED


@pytest.mark.parametrize("error", [PasswordSetError("denied"), NoKeyringError("none")])
def test_store_key_failure_names_the_env_var(memory_keyring, error):
    memory_keyring.error = error
    with pytest.raises(AEPError) as raised:
        store_key("openrouter", KEYCHAIN_KEY)
    assert str(raised.value) == "Couldn't use the system keychain."
    assert raised.value.hint == "Set OPENROUTER_API_KEY in your environment or .env instead."


def test_store_key_failure_without_an_env_var_names_only_the_keychain(memory_keyring):
    memory_keyring.error = PasswordSetError("denied")
    with pytest.raises(AEPError) as raised:
        store_key("fake", KEYCHAIN_KEY)
    assert str(raised.value) == "Couldn't use the system keychain."
    assert raised.value.hint == "Unlock your system keychain, then try again."


def test_delete_key(memory_keyring):
    store_key("anthropic", KEYCHAIN_KEY)
    delete_key("anthropic")
    assert memory_keyring.passwords == {}
    delete_key("anthropic")  # nothing stored: nothing to do


def test_delete_key_failure_raises(memory_keyring):
    store_key("anthropic", KEYCHAIN_KEY)
    memory_keyring.error = KeyringLocked("locked")
    with pytest.raises(AEPError, match="Couldn't use the system keychain."):
        delete_key("anthropic")


# --- .env files ---------------------------------------------------------------------------


def test_read_dotenv_handles_quotes_comments_export(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "# keys for practice\n"
        "\n"
        "PLAIN=plain-value\n"
        "export EXPORTED=exported-value\n"
        'DOUBLE="double value"\n'
        "SINGLE='single value'\n"
        "SPACED = spaced-value  \n"
        "COMMENTED=commented-value # a note\n"
        'QUOTED_COMMENT="quoted # not a note" # a note\n'
        "HASH_INSIDE=abc#def\n"
        "EMPTY=\n"
        "   # an indented comment\n"
    )
    assert read_dotenv(path) == {
        "PLAIN": "plain-value",
        "EXPORTED": "exported-value",
        "DOUBLE": "double value",
        "SINGLE": "single value",
        "SPACED": "spaced-value",
        "COMMENTED": "commented-value",
        "QUOTED_COMMENT": "quoted # not a note",
        "HASH_INSIDE": "abc#def",
        "EMPTY": "",
    }


def test_read_dotenv_skips_malformed_lines(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "no equals sign here\n"
        "=no-name\n"
        "1BAD=starts-with-a-digit\n"
        'UNCLOSED="no closing quote\n'
        "GOOD=good-value\n"
    )
    assert read_dotenv(path) == {"GOOD": "good-value"}


def test_read_dotenv_later_lines_win(tmp_path):
    path = tmp_path / ".env"
    path.write_text("KEY=first\nKEY=second\n")
    assert read_dotenv(path) == {"KEY": "second"}


def test_read_dotenv_handles_a_byte_order_mark_and_windows_line_ends(tmp_path):
    path = tmp_path / ".env"
    path.write_bytes(b"\xef\xbb\xbfFIRST=one\r\nSECOND=two\r\n")
    assert read_dotenv(path) == {"FIRST": "one", "SECOND": "two"}


def test_read_dotenv_without_a_file_is_empty(tmp_path):
    assert read_dotenv(tmp_path / "missing.env") == {}
    assert read_dotenv(tmp_path) == {}  # a folder, not a file
