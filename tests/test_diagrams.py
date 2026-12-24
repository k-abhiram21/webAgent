import time
import pytest
from PIL import Image
from docparse import tadpole
from docparse.core import section_text

DGM = 'diagram graph dir=TB\nnode a box "Start"\nnode b circle "End"\nedge a b line style=dashed\nedge b b "retry"'


@pytest.mark.parametrize(
    "text", ["", "node a box\nedge a missing", "node a box\nnode a box", "not a graph"]
)
def test_bad_graph(text):
    with pytest.raises(ValueError):
        tadpole.parse(text)


def test_review(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from docparse.diagram_ui import DiagramDialog
    import pymupdf

    app = QApplication.instance() or QApplication([])
    im = tmp_path / "x.png"
    Image.new("RGB", (200, 100), "white").save(im)
    pdf = tmp_path / "x.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_image((50, 50, 250, 150), filename=str(im))
        doc.save(pdf)
    part = {"label": "Page 1", "number": 1, "text": "Main text"}
    monkeypatch.setattr(tadpole, "extract_graph", lambda image, cancel: DGM)
    d = DiagramDialog(None, pdf, part)
    assert len(d.options) == 2 and d.key.startswith("Image")
    d.run.click()
    end = time.monotonic() + 5
    while d.worker:
        app.processEvents()
        assert time.monotonic() < end
        time.sleep(0.01)
    assert d.include.isEnabled() and d.graph.scene().items()
    d.reject()
    assert "diagrams" not in part
    d = DiagramDialog(None, pdf, part)
    d.editor.setPlainText(DGM + "\nedge a unknown")
    assert not d.include.isEnabled()
    d.editor.setPlainText(DGM.replace("Start", "Edited"))
    d.include.click()
    assert section_text(part).count("Edited") == 1
    d = DiagramDialog(None, pdf, part)
    assert "Edited" in d.editor.toPlainText()
    d.editor.clear()
    d.reject()
    assert "Edited" in section_text(part)
    d = DiagramDialog(None, pdf, part)
    d.remove.click()
    assert section_text(part) == "Main text" and "diagrams" not in part
