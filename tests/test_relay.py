import json
import os
import shutil
import time

import pytest

from docparse.exchange import parse_reply, submit

REQUEST = {"id": "abc", "tools": ["docparse_read_document"], "prompt": "Test prompt"}
BLOCK = '<opencode:tool name="docparse_read_document">{"path":"notes.pdf","pages":"2"}</opencode:tool>'


@pytest.mark.parametrize(
    "bad",
    [
        "",
        REQUEST["prompt"],
        BLOCK + BLOCK,
        "An example: " + BLOCK,
        BLOCK.replace("docparse_read_document", "shell"),
        BLOCK.replace('"2"', "2"),
        BLOCK.replace("path", "unexpected"),
    ],
)
def test_reject_invalid(bad):
    with pytest.raises(ValueError):
        parse_reply(REQUEST, bad)


def test_binding(tmp_path):
    assert parse_reply(REQUEST, "Answer")["text"] == "Answer"
    assert parse_reply(REQUEST, "```xml\n" + BLOCK + "\n```")["args"]["pages"] == "2"
    with pytest.raises(ValueError):
        submit(tmp_path, REQUEST, "Answer")
    (tmp_path / "abc.request").touch()
    submit(tmp_path, REQUEST, "First")
    with pytest.raises(FileExistsError):
        submit(tmp_path, REQUEST, "Another")
    assert json.loads((tmp_path / "abc.reply").read_text())["text"] == "First"


@pytest.mark.skipif(os.getenv("WEBAGENT_E2E") != "1", reason="Requires OpenCode CLI v2")
def test_panel_roundtrip(tmp_path, monkeypatch):
    assert shutil.which("opencode")
    for scope in ("DATA", "STATE", "CACHE", "CONFIG"):
        monkeypatch.setenv(f"XDG_{scope}_HOME", str(tmp_path / (".xdg-" + scope)))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from docparse.gui import QApplication, Window

    app = QApplication.instance() or QApplication([])
    assert app.platformName() == "offscreen"
    (tmp_path / "notes.txt").write_text("A synthetic test about graph traversal.")
    window = Window()
    panel = window.relay
    panel.root = tmp_path
    panel.reset()
    window.show()

    def wait(done):
        start = time.monotonic()
        while not done():
            app.processEvents()
            time.sleep(0.02)
            assert (
                time.monotonic() - start < 40 and panel.state.text() != "Interrupted"
            ), panel.note.text()
        app.processEvents()

    try:
        window.add([tmp_path / "notes.txt"])
        wait(lambda: window.worker is None)
        window.docs[0]["parts"][0]["diagrams"] = {
            "Image": 'node n1 box "Reviewed example"'
        }
        window.prompt.setPlainText("Read notes.txt")
        window.to_relay()
        assert panel.attach.isChecked() and window.tabs.currentWidget() == panel
        panel.ask.click()
        wait(lambda: panel.req)
        assert panel.req["prompt"].count("Reviewed example") == 1
        assert not panel.attach.isChecked()
        assert len(panel.req["tools"]) == 6 and all(
            n.startswith("docparse_") for n in panel.req["tools"]
        )
        QTest.keyClick(panel, Qt.Key.Key_C, Qt.KeyboardModifier.AltModifier)
        assert app.clipboard().text() == panel.req["prompt"]
        app.clipboard().setText("UNRELATED")
        QTest.qWait(1700)
        assert (
            panel.req and not panel.reply.toPlainText() and not panel.send.isEnabled()
        )
        app.clipboard().setText(
            BLOCK.replace("notes.pdf", "notes.txt").replace('"2"', '"1"')
        )
        QTest.keyClick(panel, Qt.Key.Key_V, Qt.KeyboardModifier.AltModifier)
        assert panel.send.isEnabled()
        QTest.keyClick(
            panel.reply, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier
        )
        wait(lambda: panel.req and panel.req["continuation"])
        assert "graph traversal" in panel.out.toPlainText()
        assert "Reviewed example" not in panel.out.toPlainText()
        panel.reply.setPlainText("Graph traversal.")
        panel.send.click()
        wait(lambda: panel.ask.isEnabled())
        assert panel.out.toPlainText() == "Graph traversal."
        panel.question.setText("What next?")
        panel.start()
        wait(lambda: panel.req)
        assert panel.req["continuation"] and "What next?" in panel.req["prompt"]
        panel.reply.setPlainText("Done.")
        panel.send.click()
        wait(lambda: panel.ask.isEnabled())
    finally:
        window.close()
    assert not panel.directory.exists()


PASTED = r"""\<opencode:tool name="docparse_read_document">\
{"path":"DAA/DAA UNIT-III.pdf","pages":"","mode":"auto","offset":0}\
\</opencode:tool>"""


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_markdown_tool_copy(tmp_path, newline):
    text = PASTED.replace("\n", newline)
    result = parse_reply(REQUEST, text)
    assert result["tool"] == "docparse_read_document"
    assert result["args"] == {
        "path": "DAA/DAA UNIT-III.pdf",
        "pages": "",
        "mode": "auto",
        "offset": 0,
    }
    (tmp_path / "abc.request").touch()
    submit(tmp_path, REQUEST, text)
    assert json.loads((tmp_path / "abc.reply").read_text()) == result


def test_preserve_json_escapes():
    path = r'folder\notes "example".pdf'
    text = PASTED.replace('"DAA/DAA UNIT-III.pdf"', json.dumps(path))
    assert parse_reply(REQUEST, text)["args"]["path"] == path
    assert parse_reply(REQUEST, text.replace(">", r"\>"))["args"]["path"] == path
    for bad in [
        PASTED + PASTED,
        "Example: " + PASTED,
        PASTED + " prose",
        PASTED.replace("docparse_read_document", "shell"),
        PASTED.replace("UNIT", "UN\\\nIT"),
    ]:
        with pytest.raises(ValueError):
            parse_reply(REQUEST, bad)
