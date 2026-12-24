import base64
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import pytest
from docparse import bridge


@pytest.fixture
def runtime(monkeypatch):
    with tempfile.TemporaryDirectory() as folder:
        monkeypatch.setenv("XDG_RUNTIME_DIR", folder)
        yield Path(folder)


def test_origin_and_registration(runtime, monkeypatch):
    manifest = json.loads(
        (Path(__file__).parents[1] / "browser/manifest.json").read_text()
    )
    key = hashlib.sha256(base64.b64decode(manifest["key"])).digest()[:16].hex()
    assert (
        bridge.ORIGIN
        == "chrome-extension://" + "".join(chr(97 + int(c, 16)) for c in key) + "/"
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(runtime))
    bridge.install()
    config = json.loads(next(runtime.rglob("*.json")).read_text())
    assert config["allowed_origins"] == [bridge.ORIGIN]
    assert os.access(config["path"], os.X_OK)
    assert set(manifest["permissions"]) == {
        "sidePanel", "nativeMessaging", "clipboardWrite", "activeTab", "scripting"
    }
    assert not manifest.get("host_permissions")
    assert not manifest.get("content_scripts")


def test_queue(runtime):
    with socket.socket(socket.AF_UNIX) as stale:
        stale.bind(bridge.endpoint())
    q = bridge.Queue(["First", "🧠" * 4900])
    try:
        with pytest.raises(BlockingIOError):
            bridge.Queue(["another"])
        assert not bridge.fetch(b'{"index":-1}')
        assert not bridge.fetch(b"invalid")
        assert json.loads(bridge.fetch(b'{"ping":true}')) == {"id": q.id}
        msg = b'{"index":1}'

        def call(origin):
            return subprocess.check_output(
                [sys.executable, bridge.__file__, origin],
                input=struct.pack("=I", len(msg)) + msg,
            )

        assert call("https://example.com/") == b""
        result = call(bridge.ORIGIN)
        assert struct.unpack("=I", result[:4])[0] == len(result) - 4
        assert json.loads(result[4:])["text"] == q.parts[1]
    finally:
        q.close()
    with pytest.raises(FileNotFoundError):
        bridge.fetch(b'{"index":0}')


def test_dialog_revokes_queue(runtime, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from docparse.parts_dialog import PartsDialog, QApplication

    app = QApplication.instance() or QApplication([])
    d = PartsDialog(None, "abc " * 9000)
    d.show()
    d.share.click()
    assert not d.size.isEnabled() and d.bridge.parts == tuple(d.parts)
    d.reject()
    app.processEvents()
    assert not Path(bridge.endpoint()).exists()


def test_relay_turn_and_approval(runtime):
    from docparse.relay_bridge import RelayQueue
    from docparse.chunks import split_message

    queue = RelayQueue()

    def send(**data):
        return json.loads(bridge.fetch(bridge.encode(data)))

    try:
        assert send(index=0)["total"] == 0
        prompt = "Large prompt 🧠 " * 2300
        request = {"id": "r1", "prompt": prompt, "tools": ["docparse_read_document"]}
        queue.publish(request, "First prompt")
        first = send(index=0)
        assert first["relay"] and first["total"] > 1
        assert [send(index=i)["text"] for i in range(first["total"])] == split_message(
            prompt
        )
        turn = first["turn"]
        assert "error" in send(
            action="review",
            turn=turn,
            text='<opencode:tool name="shell">{}</opencode:tool>',
        )
        block = '<opencode:tool name="docparse_read_document">{"path":"demo.txt"}</opencode:tool>'
        review = send(action="review", turn=turn, text=block)
        assert review["args"] == {"path": "demo.txt"}
        assert queue.take("r1") is None
        token = review["token"]
        assert "error" in send(action="approve", turn=turn, token="wrong")
        assert send(action="approve", turn=turn, token=token)["accepted"]
        assert "error" in send(action="approve", turn=turn, token=token)
        assert queue.take("r2") is None
        assert queue.take("r1") == block
        assert queue.take("r1") is None
        queue.publish(dict(request, id="r2"), "Continue")
        current = send(ping=True)["turn"]
        assert current != turn
        assert "error" in send(action="review", turn=turn, text=block)
        old = send(action="review", turn=current, text=block)
        text = "answer " * 7000
        final = send(action="review", turn=current, text=text)
        assert final["tool"] is None
        assert "error" in send(action="approve", turn=current, token=old["token"])
        assert send(action="approve", turn=current, token=final["token"])["accepted"]
        assert queue.take("r2") == text
    finally:
        queue.close()


def test_checkpoint_keys_include_boundaries_and_scope():
    f = bridge.fingerprint
    assert f(["a", "bc"]) == f(("a", "bc"))
    assert (
        len(
            {f(["a", "bc"]), f(["ab", "c"]), f(["a", "bd"]), f(["a", "bc"], "relay:r1")}
        )
        == 4
    )


def test_repeated_tool_requires_explicit_confirmation(runtime):
    from docparse.relay_bridge import RelayQueue

    q = RelayQueue()
    try:
        req = dict(
            id="first", prompt="Read the notes", tools=["docparse_read_document"]
        )
        q.publish(req, "Open")
        key = q.key
        block = '<opencode:tool name="docparse_read_document">%s</opencode:tool>'

        def review(args):
            return q.handle(dict(turn=q.turn, action="review", text=block % args))

        def approve(item, **flags):
            return q.handle(
                dict(turn=q.turn, action="approve", token=item["token"], **flags)
            )

        item = review('{"pages":"1","path":"demo.txt"}')
        assert not item["duplicate"]
        assert approve(item)["accepted"]
        assert q.take("first")
        q.publish(dict(req, id="second"), "Continue")
        assert q.key != key
        assert not review('{"path":"demo.txt","pages":"2"}')["duplicate"]
        item = review('{ "path": "demo.txt", "pages": "1" }')
        assert item["duplicate"]
        assert "error" in approve(item)
        assert q.take("second") is None
        assert approve(item, repeat=True)["accepted"]
        assert q.take("second")
        assert "error" in approve(item, repeat=True)
    finally:
        q.close()


def test_indicator_tracks_recent_browser_ping(runtime, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(bridge.time, "monotonic", lambda: now[0])
    queue = bridge.Queue(["part"])
    try:
        assert not queue.connected()
        bridge.fetch(b'{"ping":true}')
        assert queue.connected()
        now[0] += 4
        assert not queue.connected()
    finally:
        queue.close()
