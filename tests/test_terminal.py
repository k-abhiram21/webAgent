import json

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
