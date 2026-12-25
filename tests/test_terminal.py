import json
import sys

from docparse.exchange import setup
from docparse.relay_bridge import RelayQueue
from docparse.terminal import poll


def test_terminal_uses_native_permissions(tmp_path):
    setup(tmp_path, tmp_path, coding=True, interactive=True)
    config = json.loads((tmp_path / "opencode.json").read_text())
    agent = config["agents"][config["default_agent"]]
    assert agent["model"] == config["model"] == "webagent/relay"
    assert "mcp" not in config
    rules = {r["action"]: r["effect"] for r in agent["permissions"]}
    assert rules == dict(
        read="allow",
        glob="allow",
        grep="allow",
        write="ask",
        edit="ask",
        shell="ask",
        **{"*": "deny"},
    )


def test_terminal_cancel_and_submit(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    q = RelayQueue(interactive=True)
    try:

        def start(key):
            path = tmp_path / (key + ".request")
            path.write_text(
                json.dumps(
                    {
                        "id": key,
                        "project": str(tmp_path),
                        "prompt": "test",
                        "tools": ["write"],
                        "continuation": False,
                    }
                )
            )
            return poll(tmp_path, q, None)

        first = start("a")
        assert q.handle({"ping": True})["interactive"]
        old = q.turn
        (tmp_path / "a.request").unlink()
        assert poll(tmp_path, q, first) is None
        second = start("b")
        assert "error" in q.handle({"turn": old, "action": "review", "text": "stale"})
        token = q.handle(
            {
                "turn": q.turn,
                "action": "review",
                "text": '<opencode:tool name="write">{"path":"x","content":"y"}</opencode:tool>',
            }
        )["token"]
        assert poll(tmp_path, q, second) == second
        q.handle({"turn": q.turn, "action": "approve", "token": token})
        assert poll(tmp_path, q, second) is None
        assert not (tmp_path / "x").exists()
        assert json.loads((tmp_path / "b.reply").read_text())["tool"] == "write"
        assert poll(tmp_path, q, None) is None
        last = start("c")
        token = q.handle({"turn": q.turn, "action": "review", "text": "done"})["token"]
        q.handle({"turn": q.turn, "action": "approve", "token": token})
        assert poll(tmp_path, q, last) is None
        assert q.status == "Answer received"
    finally:
        q.close()


def test_launcher_limits_model_selection_to_relay(tmp_path, monkeypatch):
    from docparse import terminal

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["webagent-code", str(tmp_path)])
    monkeypatch.setattr(terminal.shutil, "which", lambda _: sys.executable)
    launched = []

    class Finished:
        returncode = 0

        def __init__(self, cmd, cwd, env):
            assert env["XDG_STATE_HOME"] == env["WEBAGENT_INBOX"] + "/state"
            assert env["WEBAGENT_STATE"].startswith(str(tmp_path))
            launched.append(json.loads(env["OPENCODE_CONFIG_CONTENT"]))

        def poll(self):
            return self.returncode

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(terminal.subprocess, "Popen", Finished)
    assert terminal.main() == 0
    assert launched == [
        {
            "model": "webagent/relay",
            "default_agent": "webagent-code",
            "enabled_providers": ["webagent"],
        }
    ]


def test_switch_replaces_only_the_browser_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    q = RelayQueue(interactive=True)
    try:
        q.publish(
            {
                "id": "native",
                "prompt": "delta",
                "handoff": "history and delta",
                "tools": [],
                "continuation": True,
            },
            "Continue",
        )
        old = q.turn
        review = q.handle({"turn": old, "action": "review", "text": "old"})
        assert q.handle({"turn": old, "action": "switch"})["switched"]
        current = q.handle({"index": 0})
        assert current["text"] == "history and delta"
        assert not current["canSwitch"] and not current["continuation"]
        assert old != q.turn
        for turn in (old, q.turn):
            assert "error" in q.handle(
                {"turn": turn, "action": "approve", "token": review["token"]}
            )
        token = q.handle({"turn": q.turn, "action": "review", "text": "new"})["token"]
        assert q.handle({"turn": q.turn, "action": "approve", "token": token})[
            "accepted"
        ]
        assert q.take("native") == "new"
    finally:
        q.close()
