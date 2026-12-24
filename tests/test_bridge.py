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
    assert not set(manifest["permissions"]) & {"clipboardRead", "tabs", "scripting"}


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
