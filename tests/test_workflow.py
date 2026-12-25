import json

import pytest

from docparse.coding import NATIVE
from docparse.exchange import parse_reply
from docparse.relay_bridge import RelayQueue


@pytest.fixture
def request_data(tmp_path):
    return {
        "id": "t",
        "tools": list(NATIVE),
        "project": str(tmp_path),
        "prompt": "task",
        "interactive": True,
    }


def batch(calls):
    return f"<opencode:tools>{json.dumps(calls)}</opencode:tools>"


def test_groups_validate_all_targets_before_first_approval(request_data):
    calls = [
        {"tool": "write", "args": {"path": str(i), "content": "a"}} for i in range(30)
    ]
    assert len(parse_reply(request_data, batch(calls))["calls"]) == 30
    with pytest.raises(ValueError, match="30"):
        parse_reply(request_data, batch(calls + calls[:1]))
    with pytest.raises(ValueError, match="10"):
        parse_reply(dict(request_data, interactive=False), batch(calls))
    with pytest.raises(ValueError, match="Conflicting"):
        parse_reply(request_data, batch(calls[:10] + calls[:1]))


def test_paste_recovery_only_for_whitespace(request_data):
    text = (
        '<opencode:tool name="write">{"path":"a","content":"one\ntwo"}</opencode:tool>'
    )
    result = parse_reply(request_data, text)
    assert result["normalized"] and result["args"]["content"] == "one\ntwo"
    for bad in ["\x01", '"', "\n\x00"]:
        with pytest.raises(ValueError):
            parse_reply(request_data, text.replace("\n", bad))
    with pytest.raises(ValueError):
        parse_reply(dict(request_data, interactive=False), text)


def test_full_toggle_and_remaining_require_current_turn(
    request_data, tmp_path, monkeypatch, request
):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    queue = RelayQueue(interactive=True)
    request.addfinalizer(queue.close)
    calls = [{"tool": "read", "args": {"path": "a", "offset": 4, "limit": 10}}]
    queue.publish(dict(request_data, full="complete", remaining=calls), "ready")
    turn = queue.turn
    assert queue.handle({"action": "expand", "turn": turn})["text"] == "complete"
    assert queue.handle({"action": "expand", "turn": turn})["text"] == "task"
    text = queue.handle({"action": "remaining", "turn": turn})["text"]
    review = queue.handle({"action": "review", "turn": turn, "text": text})
    assert review["args"] == calls
    assert queue.take("t") is None
    queue.publish(request_data, "next")
    for action in ("approve", "expand", "remaining"):
        assert "error" in queue.handle(
            {"action": action, "turn": turn, "token": review["token"]}
        )


def test_full_results_by_default_and_switch_invalidates_review(
    request_data, tmp_path, monkeypatch, request
):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    q = RelayQueue(interactive=True)
    request.addfinalizer(q.close)
    q.publish(
        dict(request_data, preferFull=True, full="a" * 14000, continuation=True),
        "results",
    )
    first = q.handle({"index": 0})
    assert first["total"] == 2 and first["expanded"] and first["continuation"]
    token = q.handle({"action": "review", "turn": q.turn, "text": "done"})["token"]
    brief = q.handle({"action": "expand", "turn": q.turn})
    assert not brief["expanded"] and brief["total"] == 1
    assert "error" in q.handle({"action": "approve", "turn": q.turn, "token": token})
