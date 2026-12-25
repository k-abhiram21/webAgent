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


@pytest.mark.skipif(os.getenv("WEBAGENT_E2E") != "1", reason="Requires OpenCode")
def test_ten_reads_without_early_checkpoint(config, monkeypatch, tmp_path):
    """Use only a local provider and an isolated, read-only test workload."""
    import json
    import tempfile
    import time

    from docparse.bridge import encode, fetch

    for key in ("HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        monkeypatch.setenv(key, str(tmp_path / key))
    for key in ("WEBAGENT_INBOX", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"enabled_providers":["webagent"]}')
    monkeypatch.setenv("OPENCODE_DISABLE_AUTOUPDATE", "1")
    register("install")
    project = tmp_path / "project"
    project.mkdir()
    for n in range(10):
        (project / f"note{n}.txt").write_text(("x" * 119 + "\n") * 68 + f"END {n}")

    def ask(**data):
        return json.loads(fetch(encode(data)))

    with tempfile.TemporaryDirectory() as runtime:
        monkeypatch.setenv("XDG_RUNTIME_DIR", runtime)
        proc = subprocess.Popen(
            [
                "opencode",
                "run",
                "--standalone",
                "--model",
                "webagent/relay",
                "Read ten files.",
            ],
            cwd=project,
            stdout=subprocess.DEVNULL,
        )
        try:
            turn = None
            deadline = time.monotonic() + 45
            for n in range(11):
                while True:
                    assert proc.poll() is None and time.monotonic() < deadline
                    time.sleep(0.1)
                    try:
                        item = ask(index=0)
                    except OSError:
                        continue
                    if item.get("total") and item["turn"] != turn:
                        break
                turn = item["turn"]
                assert not item["summary"] and item["total"] == 1
                if n:
                    assert f"END {n - 1}" in item["text"]
                    assert "succeeded" in item["receipt"]
                reply = (
                    (
                        '<opencode:tool name="read">'
                        + json.dumps({"path": f"note{n}.txt"})
                        + "</opencode:tool>"
                    )
                    if n < 10
                    else "Finished."
                )
                review = ask(turn=turn, action="review", text=reply)
                assert ask(turn=turn, action="approve", token=review["token"])[
                    "accepted"
                ]
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
