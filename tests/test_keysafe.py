"""Keys in the system credential store (keysafe.py, config.Config.api_key)."""

import subprocess
import sys
import uuid

import pytest

from opensky import keysafe
from opensky.config import Config


def _done(stdout="", returncode=0):
    return subprocess.CompletedProcess([], returncode, stdout, "")


def test_linux_uses_secret_tool_and_keeps_the_key_off_the_command_line(monkeypatch):
    calls = []

    def fake(*args, stdin=None):
        calls.append((list(args), stdin))
        return _done("sk-linux\n")

    monkeypatch.setattr(keysafe.shutil, "which", lambda name: "/usr/bin/secret-tool")
    monkeypatch.setattr(keysafe, "_secret_tool", fake)

    assert keysafe.load("openai", platform="linux") == "sk-linux"
    assert calls[-1][0] == ["lookup", "service", "OpenSky", "account", "openai"]

    keysafe.store("openai", "sk-new", platform="linux")
    assert calls[-1][1] == "sk-new"
    assert "service" in calls[-1][0] and "OpenSky" in calls[-1][0]

    assert keysafe.delete("openai", platform="linux") is True
    assert calls[-1][0][:2] == ["clear", "service"]


def test_linux_without_secret_tool_has_no_saved_key(monkeypatch):
    monkeypatch.setattr(keysafe.shutil, "which", lambda name: None)
    assert keysafe.load("openai", platform="linux") is None
    assert keysafe.delete("openai", platform="linux") is False
    with pytest.raises(keysafe.KeyStoreError, match="libsecret-tools"):
        keysafe.store("openai", "sk-x", platform="linux")


def test_mac_uses_the_keychain_security_tool(monkeypatch):
    calls = []

    def fake(*args):
        calls.append(args)
        return _done("sk-mac\n")

    monkeypatch.setattr(keysafe.shutil, "which", lambda name: "/usr/bin/security")
    monkeypatch.setattr(keysafe, "_security", fake)

    assert keysafe.load("anthropic", platform="darwin") == "sk-mac"
    keysafe.store("anthropic", "sk-new", platform="darwin")
    assert keysafe.delete("anthropic", platform="darwin") is True
    assert any("find-generic-password" in a for a in calls[0])
    assert any("add-generic-password" in a for a in calls[1])
    assert any("delete-generic-password" in a for a in calls[2])


def test_a_saved_key_is_used_only_after_the_environment(monkeypatch):
    cfg = Config()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(keysafe, "load", lambda vendor: "saved" if vendor == "openai" else None)
    monkeypatch.setattr(keysafe, "label", lambda platform=None: "the test store")

    assert cfg.api_key("openai") == "saved"
    assert cfg.api_key_source("openai") == "the test store (saved key)"
    assert cfg.api_key("anthropic") is None

    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert cfg.api_key("openai") == "from-env"
    assert cfg.api_key_source("openai") == "OPENAI_API_KEY"


@pytest.mark.skipif(sys.platform != "win32" or not keysafe.available(), reason="needs Windows Credential Manager")
def test_windows_credential_manager_round_trip():
    vendor = "opensky-test-" + uuid.uuid4().hex[:8]
    try:
        keysafe.store(vendor, "sk-test-not-a-real-key")
        assert keysafe.load(vendor) == "sk-test-not-a-real-key"
    finally:
        assert keysafe.delete(vendor) is True
    assert keysafe.load(vendor) is None
