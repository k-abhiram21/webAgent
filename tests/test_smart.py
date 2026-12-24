import pymupdf
import pytest

from docparse import core
from docparse.smart import report, supplement


@pytest.fixture
def mixed(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CACHE", tmp_path / "cache")
    path = tmp_path / "mixed.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text(
            (40, 40),
            "A recurring college header with enough text to defeat sparse detection",
        )
        page.insert_text((40, 780), "Footer")
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 120), False)
        pix.clear_with(255)
        page.insert_image((50, 120, 350, 240), pixmap=pix)
        doc.save(path)
    return path


def test_mixed(mixed, monkeypatch):
    monkeypatch.setattr(
        core, "ocr", lambda image: ("Solution space with three nodes", "OCR")
    )
    assert "Solution space" not in core.render([core.extract(mixed, mode="fast")])
    doc = core.extract(mixed)
    s = doc["parts"][0]["text"]
    assert s.index("header") < s.index("Solution space") < s.index("Footer")
    assert "1/1 images" in report(doc)
    assert "Little native" in report(doc)
    monkeypatch.setattr(core, "ocr", lambda image: pytest.fail("cache miss"))
    assert core.extract(mixed, mode="smart") == doc
    result = {"parts": [{"number": 1, "method": "AI vision", "text": "Graph A to B"}]}
    supplement(doc, result)
    supplement(doc, result)
    assert core.render([doc]).count("Graph A to B") == 1
    assert s in core.render([doc])


def test_missing_ocr(mixed, monkeypatch):
    def fail(image):
        raise FileNotFoundError("tesseract")

    monkeypatch.setattr(core, "ocr", fail)
    d = core.extract(mixed)
    assert "OCR failed" in report(d)
    assert "header" in core.render([d])
    monkeypatch.setattr(core, "ocr", lambda image: ("recovered", "OCR"))
    assert "recovered" in core.render([core.extract(mixed)])


def test_duplicate_layer(mixed, monkeypatch):
    monkeypatch.setattr(
        core, "ocr", lambda image: ("A recurring college header", "OCR")
    )
    assert core.render([core.extract(mixed)]).count("recurring college") == 1


def test_quality_dialog(mixed, monkeypatch):
    import time

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from docparse import gui

    app = gui.QApplication.instance() or gui.QApplication([])

    def fake(path, spec, mode, **options):
        if mode == "vision":
            assert spec == "1"
            return {
                "source": path.name,
                "parts": [{"number": 1, "method": "AI vision", "text": "Graph A to B"}],
            }
        return core.extract(path, spec, mode, **options)

    monkeypatch.setattr(gui, "extract", fake)
    monkeypatch.setattr(core, "ocr", lambda image: ("First image", "OCR"))
    w = gui.Window([mixed], True)

    def wait():
        deadline = time.monotonic() + 5
        while w.worker:
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < deadline
        app.processEvents()

    wait()

    def click():
        dialog = app.activeModalWidget()
        buttons = dialog.findChildren(gui.QPushButton)
        for b in buttons:
            if b.text().startswith("Select "):
                b.click()
        if dialog.findChild(gui.QLineEdit).text() == "1":
            for b in buttons:
                if b.text().startswith("Add local vision"):
                    b.click()
                    return
        dialog.reject()

    gui.QTimer.singleShot(0, click)
    w.quality_report()
    wait()
    assert "First image" in w.payload and "Graph A to B" in w.payload
    assert len(w.docs) == 1
    w.close()
