import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import pytest

from docparse import core


@pytest.fixture(autouse=True)
def local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CACHE", tmp_path / "cache")


def test_ranges():
    assert core.pages("1, 3-5,5", 6) == [1, 3, 4, 5]
    for s in ("0", "3-2", "x", "9"):
        with pytest.raises(ValueError):
            core.pages(s, 6)


def test_cache_and_selection(tmp_path):
    p = tmp_path / "test.txt"
    p.write_text("There")
    d = core.extract(p, private=True)
    assert not core.CACHE.exists()
    assert core.select(d, query="THE")["parts"]
    assert core.extract(p) == d
    assert core.CACHE.exists()
    p.write_text("Updated")
    assert "Updated" in core.render([core.extract(p)])


def test_pdf(tmp_path):
    import pymupdf as pdf

    path = tmp_path / "test.pdf"
    with pdf.open() as doc:
        for i in range(2):
            doc.new_page().insert_text(
                (45, 52), f"Page number {i + 1} includes readable text for testing."
            )
        doc.save(path)
    d = core.extract(path, "2")
    assert d["parts"][0]["number"] == 2
    assert "number 2" in core.render([d])


def test_sheet(tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["id", "note"])
    book.active.append([0, "hello"])
    p = tmp_path / "test.xlsx"
    book.save(p)
    assert "| 0 | hello |" in core.render([core.extract(p)])


def test_gui(tmp_path):
    from docparse.gui import QApplication, Window

    app = QApplication.instance() or QApplication([])
    w = Window()
    f = tmp_path / "doc.md"
    f.write_text("Test file")
    w.add([f])
    import time

    start = time.time()
    while w.worker:
        app.processEvents()
        time.sleep(0.01)
        assert time.time() - start < 10
    w.copy()
    assert "Test file" in app.clipboard().text()
    w.search.setText("absent")
    assert not w.preview.toPlainText()
    w.close()


def test_advanced_stdout_is_json(tmp_path):
    import json
    import subprocess
    import sys

    import pymupdf as pdf

    path = tmp_path / "advanced.pdf"
    with pdf.open() as doc:
        doc.new_page().insert_text(
            (45, 52), "This is a sample PDF for advanced mode testing."
        )
        doc.save(path)
    out = subprocess.check_output(
        [
            sys.executable,
            "-m",
            "docparse",
            str(path),
            "--mode",
            "advanced",
            "--format",
            "json",
            "--private",
        ]
    )
    assert "sample PDF" in json.loads(out)[0]["parts"][0]["text"]


def test_scanned_page(tmp_path):
    import pymupdf as pdf

    path = tmp_path / "scan.pdf"
    with pdf.open() as source, pdf.open() as scan:
        page = source.new_page(width=550, height=180)
        page.insert_text((30, 80), "ALGORITHMS AND DATA", fontsize=28)
        image = page.get_pixmap(dpi=180).tobytes("png")
        sheet = scan.new_page(width=550, height=180)
        sheet.insert_image(sheet.rect, stream=image)
        scan.save(path)
    part = core.extract(path)["parts"][0]
    assert part["method"].startswith("OCR")
    assert "ALGORITHMS" in part["text"]


def test_office(tmp_path):
    from docx import Document
    from pptx import Presentation

    doc = Document()
    doc.add_paragraph("First paragraph")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Cell content"
    path = tmp_path / "notes.docx"
    doc.save(path)
    text = core.render([core.extract(path)])
    assert text.index("First paragraph") < text.index("Cell content")
    slides = Presentation()
    for title in ["One", "Two"]:
        slide = slides.slides.add_slide(slides.slide_layouts[0])
        slide.shapes.title.text = title
    path = tmp_path / "slides.pptx"
    slides.save(path)
    assert core.extract(path, "2")["parts"][0]["text"] == "Two"


def test_local_vision_on_selected_page(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import pymupdf
    from docparse import vision

    path = tmp_path / "slides.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.new_page()
        pdf.save(path)
    with pytest.raises(ValueError, match="Select PDF pages"):
        core.extract(path, mode="vision")

    calls = []

    @contextmanager
    def server(root, name):
        calls.append("start")
        yield 1234
        calls.append("stop")

    def inference(port, route, body, timeout):
        assert route == "/api/generate" and body["images"]
        assert port == 1234
        return {"response": "Two nodes connected by a line."}

    monkeypatch.setattr(vision, "settings", lambda: (tmp_path, "test"))
    monkeypatch.setattr(vision, "local_server", server)
    monkeypatch.setattr(vision, "request", inference)
    result = core.extract(path, "2", "vision")
    assert "Page 2 · AI vision" in core.render([result])
    assert core.extract(path, "2", "vision") == result
    assert calls == ["start", "stop"]


def test_vision_gui(tmp_path, monkeypatch):
    from docparse import vision
    from docparse.gui import QApplication, Window
    from contextlib import nullcontext
    import time

    image = tmp_path / "image.png"
    core.Image.new("RGB", (120, 120), "white").save(image)
    monkeypatch.setattr(core, "ocr", lambda im: ("original", "OCR"))
    monkeypatch.setattr(vision, "settings", lambda: (tmp_path, "test"))
    monkeypatch.setattr(vision, "local_server", lambda *_: nullcontext(1234))
    monkeypatch.setattr(
        vision, "describe", lambda *_: ("transcription", "AI vision · test")
    )
    app = QApplication.instance() or QApplication([])
    w = Window([image])

    def wait():
        start = time.time()
        while w.worker:
            app.processEvents()
            time.sleep(0.01)
            assert time.time() - start < 10

    wait()
    w.vision()
    wait()
    assert "transcription" in w.preview.toPlainText()
    w.list.setCurrentRow(0)
    assert "original" in w.preview.toPlainText()
    w.close()


def test_document_picker(tmp_path, monkeypatch):
    from docparse import picker

    docs = [tmp_path / "Notes 1.pdf", tmp_path / "notes.docx", tmp_path / "lab.doc"]

    def native(parent, args):
        assert "--multiple" in args and "--separate-output" in args
        assert args[-2] == str(tmp_path)
        for suffix in ("*.pdf", "*.docx", "*.doc", "*.png"):
            assert suffix in args[-1].split(";;")[0]
        return list(map(str, docs))

    monkeypatch.setattr(picker, "native", native)
    assert picker.choose_files(None, tmp_path) == docs
    monkeypatch.setattr(picker, "native", lambda *_: [])
    assert picker.choose_files(None, tmp_path) == []


def test_compose_without_opencode(tmp_path, monkeypatch):
    import json
    import time
    from docparse.gui import QApplication, Window

    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    files = [tmp_path / "one.txt", tmp_path / "two.md"]
    for path in files:
        path.write_text(path.stem * 4500)
    w = Window(files, private=True)
    w.prompt.setPlainText("Compare both")
    assert not w.copy_button.isEnabled()
    start = time.time()
    while w.worker:
        app.processEvents()
        time.sleep(0.01)
        assert time.time() - start < 10
    w.copy()
    message = app.clipboard().text()
    assert message.startswith("Compare both")
    assert all(f.read_text() in message for f in files)
    assert str(tmp_path) not in message and "opencode:tool" not in message
    w.fmt.setCurrentText("JSON")
    w.copy()
    assert len(json.loads(app.clipboard().text())["documents"]) == 2
    w.remove_selected()
    assert len(w.docs) == 1
    w.clear()
    assert not w.copy_button.isEnabled()
    w.close()


def test_progress_counts_selected_pages(tmp_path):
    import pymupdf
    from docparse.core import extract

    path = tmp_path / "selected.pdf"
    with pymupdf.open() as doc:
        for i in range(4):
            doc.new_page().insert_text((40, 40), str(i))
        doc.save(path)
    counts = []
    extract(
        path,
        "2,4",
        mode="text",
        private=True,
        on_count=lambda n, total: counts.append((n, total)),
    )
    assert counts == [(1, 2), (2, 2)]
