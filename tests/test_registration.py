import os
import subprocess

import pytest

from docparse.registration import plugin_path, register


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    root = tmp_path / "opencode"
    root.mkdir()
    original = root / "opencode.json"
    original.write_text(
        '{"model":"example/other","provider":{"example":{"name":"Other","npm":"@ai-sdk/openai-compatible","models":{"other":{"name":"Other Model"}}}}}'
    )
    return original


def test_registration(config):
    before = config.read_bytes()
    assert register("status") == "Not installed"
    assert register("install") == register("install") == "Installed"
    assert register("status") == "Installed"
    assert register("remove") == "Removed"
    assert not plugin_path().exists()
    assert config.read_bytes() == before


def test_conflicts(config):
    register("install")
    path = plugin_path() / "server.js"
    path.write_text("custom")
    for action in ("install", "remove"):
        with pytest.raises(ValueError):
            register(action)
    assert path.read_text() == "custom"
    path.unlink()
    path.symlink_to(config)
    with pytest.raises(ValueError):
        register("remove")


@pytest.mark.skipif(os.getenv("WEBAGENT_E2E") != "1", reason="Requires OpenCode")
def test_model_discovery(config, monkeypatch, tmp_path):
    for key in (
        "HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
    ):
        monkeypatch.setenv(key, str(tmp_path / key))
    monkeypatch.delenv("WEBAGENT_INBOX", raising=False)
    register("install")
    result = subprocess.run(
        ["opencode", "models", "--standalone"],
        cwd=tmp_path,
        check=True,
        text=True,
        capture_output=True,
        timeout=45,
    )
    models = result.stdout.splitlines()
    assert "example/other" in models
    assert models.count("webagent/relay") == 1
    assert not (tmp_path / "XDG_RUNTIME_DIR/webagent-queue.sock").exists()
