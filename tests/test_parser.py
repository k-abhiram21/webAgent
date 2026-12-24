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
