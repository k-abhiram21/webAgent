import json
import os
import time

import pytest

from docparse.coding import NATIVE, preview
from docparse.exchange import parse_reply


def block(tool, **args):
    return f'<opencode:tool name="{tool}">\n{json.dumps(args)}\n</opencode:tool>'


def test_guards(tmp_path):
    req = {
        "id": "x",
        "tools": list(NATIVE),
        "prompt": "create",
        "project": str(tmp_path),
    }
    (tmp_path / "link").symlink_to(tmp_path.parent)
    for bad in ("../out", "/tmp/out", "link/out", ".git/config", "opencode.json", ""):
        with pytest.raises(ValueError):
            parse_reply(req, block("write", path=bad, content="a"))
    for bad in [
        block("shell", command="pwd", background=True),
        block("read", path="x", limit=False),
        block("glob", pattern="../*"),
    ]:
        with pytest.raises(ValueError):
            parse_reply(req, bad)
    text = block("write", path="a", content="line 1\nline 2")
    parsed = parse_reply(req, "```xml\n" + text + "\n```")
    assert "+line 2" in preview(tmp_path, "write", parsed["args"])
    del req["project"]
    with pytest.raises(ValueError):
        parse_reply(req, text)


@pytest.mark.skipif(os.getenv("WEBAGENT_E2E") != "1", reason="OpenCode standalone")
def test_native(tmp_path, monkeypatch):
    for scope in ("DATA", "STATE", "CACHE", "CONFIG"):
        monkeypatch.setenv(f"XDG_{scope}_HOME", str(tmp_path / (".xdg-" + scope)))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer

    from docparse.gui import QApplication, Window

    app = QApplication.instance() or QApplication([])
    w = Window()
    p = w.relay
    p.coding.click()
    assert not p.root
    p.root = tmp_path
    p.reset()

    def wait(done):
        start = time.monotonic()
        while not done():
            app.processEvents()
            time.sleep(0.03)
            assert time.monotonic() - start < 35 and p.state.text() != "Interrupted", (
                p.note.text()
            )

    def respond(text, approve=None):
        old = p.req
        p.reply.setPlainText(text)
        assert p.send.isEnabled(), p.note.text()
        if approve is not None:

            def confirm():
                dialog = app.activeModalWidget()
                if approve:
                    dialog.accept()
                else:
                    dialog.reject()

            QTimer.singleShot(100, confirm)
        p.send.click()
        if approve is False:
            return
        wait(lambda: p.req and p.req != old)
        print(p.req["prompt"][-330:], flush=True)

    try:
        p.question.setText("Test local tools")
        p.ask.click()
        wait(lambda: p.req)
        assert set(p.req["tools"]) == set(NATIVE), p.req
        writes = batch(
            ("write", {"path": "alpha.md", "content": "first marker"}),
            ("write", {"path": "beta.md", "content": "second marker"}),
        )
        respond(writes, False)
        assert not list(tmp_path.glob("*.md"))
        respond(writes, True)
        assert (
            p.req["continuation"] and p.req["prompt"].count("Tool result (write,") == 2
        )
        assert (
            "2/2" in p.receipt.text()
            and "alpha.md" in p.receipt.text()
            and "beta.md" in p.receipt.text()
        )
        respond(
            batch(("read", {"path": "alpha.md"}), ("read", {"path": "beta.md"})), True
        )
        assert all(m in p.req["prompt"] for m in ("first marker", "second marker"))
        respond(
            batch(("read", {"path": "alpha.md"}), ("read", {"path": "missing.md"})),
            True,
        )
        assert "first marker" in p.req["prompt"] and "missing.md" in p.req["prompt"]
        assert p.receipt_failed and "2/2" in p.receipt.text(), p.receipt.text()
        file = tmp_path / "sample.txt"
        write = block("write", path=file.name, content="hello")
        respond(write, False)
        assert not file.exists()
        assert "sample.txt" not in p.receipt.text()
        respond(write, True)
        assert file.read_text() == "hello"
        assert "File written · sample.txt" in p.receipt.text()
        respond(block("read", path=file.name))
        assert "hello" in p.req["prompt"]
        respond(
            block("edit", path=file.name, oldString="hello", newString="world"), True
        )
        assert file.read_text() == "world"
        for tool, pattern in [("glob", "*.txt"), ("grep", "world")]:
            respond(block(tool, pattern=pattern))
            assert file.name in p.req["prompt"]
            assert "File edited · sample.txt" in p.receipt.text()
            if tool == "glob":
                assert "1 match" in p.receipt.text()
        respond(block("shell", command="printf 'shell-ok'"), True)
        assert "shell-ok" in p.req["prompt"]
        p.reply.setPlainText("Complete")
        p.send.click()
        wait(lambda: p.ask.isEnabled())
        assert p.out.toPlainText() == "Complete"
        assert "Nothing left to send" in p.note.text()
        assert "File edited" in p.receipt.text()
        p.reset()
        assert not p.receipt.text()
    finally:
        w.close()


def test_receipt_requires_success():
    from docparse.receipts import tool_receipt

    assert tool_receipt({"tool": "write", "state": {"status": "running"}}) is None
    message, failed = tool_receipt(
        {"tool": "write", "state": {"status": "error", "output": "File written"}}
    )
    assert failed and "File written" not in message


def test_svg_escape():
    request = {"id": "example", "prompt": "test", "project": ".", "tools": ["write"]}
    xml = block("write", path="logo.html", content="<svg></svg>").replace(
        "<svg></svg>", r"\u003csvg>\u003c/svg>"
    )
    assert parse_reply(request, xml)["args"]["content"] == "<svg></svg>"


def batch(*calls):
    return (
        "<opencode:tools>"
        + json.dumps([{"tool": name, "args": args} for name, args in calls])
        + "</opencode:tools>"
    )


def test_batch_guards(tmp_path):
    req = {"id": "t", "tools": list(NATIVE), "prompt": "test", "project": str(tmp_path)}
    write = ("write", {"path": "a", "content": "hi"})
    read = ("read", {"path": "a"})
    for bad in [
        batch(),
        batch(*[read] * 11),
        batch(write, read),
        batch(write, write),
        batch(write, ("write", {"path": "a/b", "content": "two"})),
        batch(write, ("write", {"path": "../bad", "content": "two"})),
        batch(("shell", {"command": "pwd"})),
        batch(("bad", {})),
        batch(read) + batch(read),
    ]:
        with pytest.raises(ValueError):
            parse_reply(req, bad)
    assert len(parse_reply(req, batch(*[read] * 10))["calls"]) == 10
    del req["project"]
    with pytest.raises(ValueError):
        parse_reply(req, batch(read))


def test_batch_review_binds_full_list(tmp_path, monkeypatch):
    from docparse.relay_bridge import RelayQueue

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    queue = RelayQueue()
    try:
        req = {
            "id": "abc",
            "project": str(tmp_path),
            "prompt": "inspect",
            "tools": list(NATIVE),
        }
        queue.publish(req, "Ready")
        text = batch(("glob", {"pattern": "*.ts"}), ("read", {"path": "a.ts"}))
        data = queue.handle({"turn": queue.turn, "action": "review", "text": text})
        assert data["tool"] == "batch" and len(data["args"]) == 2
        assert queue.take("abc") is None
        new = queue.handle(
            {
                "turn": queue.turn,
                "action": "review",
                "text": text.replace("a.ts", "b.ts"),
            }
        )
        assert "error" in queue.handle(
            {"turn": queue.turn, "action": "approve", "token": data["token"]}
        )
        assert queue.handle(
            {"turn": queue.turn, "action": "approve", "token": new["token"]}
        )["accepted"]
        assert queue.take("abc") == text.replace("a.ts", "b.ts")
    finally:
        queue.close()
