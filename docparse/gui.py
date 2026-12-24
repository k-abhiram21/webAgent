import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFontDatabase, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .core import FORMATS, IMAGES, clear_cache, extract, render, select

STYLE = """
QWidget {background:#f4f6fb;color:#182842;font:14px 'Noto Sans'}
QLabel#brand {font-size:24px;font-weight:bold;letter-spacing:-1px}
QLabel#minor {color:#506580;font-size:12px}
QListWidget,QPlainTextEdit,QLineEdit,QComboBox,QPushButton {background:white;border:1px solid #d3dce9;border-radius:7px;padding:8px;selection-background-color:#c5e6ff;selection-color:#102c44}
QListWidget::item {padding:10px 4px;border-radius:5px}
QListWidget::item:selected {background:#dce7fe;color:#184394}
QPushButton {font-weight:600;padding:8px 14px}
QPushButton:hover {border-color:#345dcf}
QPushButton#main {background:#244fc1;color:white;border:none;padding:10px 17px}
QPushButton#main:hover {background:#113791}
QCheckBox::indicator {background:white;border:1px solid #93a2bf;border-radius:4px;width:14px;height:14px}
QCheckBox::indicator:checked {background:#244fc1}
"""


class Worker(QThread):
    progress = Signal(str)
    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, path, mode, private, spec=""):
        super().__init__()
        self.args = path, mode, private, spec

    def run(self):
        path, mode, private, spec = self.args
        try:
            self.ready.emit(
                extract(
                    path, spec, mode=mode, private=private, progress=self.progress.emit
                )
            )
        except Exception as e:
            self.failed.emit(str(e))


class Window(QMainWindow):
    def __init__(self, files=(), private=False):
        super().__init__()
        self.setWindowTitle("DocParse   •   WebAgent")
        self.resize(1110, 720)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)
        self.temp = TemporaryDirectory()
        self.docs = {}
        self.queue = []
        self.worker = None
        self.inputs = set()
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(20)
        left = QVBoxLayout()
        right = QVBoxLayout()
        layout.addLayout(left)
        layout.addLayout(right, 1)

        def label(t, minor=True):
            x = QLabel(t)
            x.setObjectName("minor" if minor else "brand")
            return x

        def button(t, fn, primary=False):
            b = QPushButton(t)
            if primary:
                b.setObjectName("main")
            b.clicked.connect(lambda: fn())
            return b

        def row(parent, *widgets):
            r = QHBoxLayout()
            parent.addLayout(r)
            for w in widgets:
                r.addWidget(w)
            return r

        left.addWidget(label("DocParse", False))
        left.addWidget(label("LOCAL DOCUMENT WORKSPACE"))
        row(
            left,
            button("+ Add files", self.browse, True),
            button("Paste image", self.paste),
        )
        self.mode = QComboBox()
        self.mode.addItems(["Auto", "Text", "OCR", "Layout", "Advanced"])
        row(left, label("PDF mode for new files"), self.mode)
        self.private = QCheckBox("Skip cache for new files")
        self.private.setChecked(private)
        left.addWidget(self.private)
        self.list = QListWidget()
        self.list.setFixedWidth(268)
        left.addWidget(self.list)
        self.merge = QCheckBox("Combine all documents")
        left.addWidget(self.merge)
        left.addWidget(button("Read page with local vision", self.vision))

        row(left, button("Clear list", self.clear), button("Clear cache", self.purge))
        self.feedback = label("Drop files anywhere to begin")
        self.feedback.setWordWrap(True)
        self.feedback.setFixedWidth(265)
        left.addWidget(self.feedback)
        self.fmt = QComboBox()
        self.fmt.addItems(["Markdown", "Text", "Compact", "JSON"])
        row(
            right,
            label("Preview", False),
            button("View original", self.original),
            self.fmt,
        ).insertStretch(1)
        self.range = QLineEdit()
        self.range.setPlaceholderText("Pages or slides • 1, 3-6")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by text in section")
        row(right, self.range, self.search)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        self.preview.setPlaceholderText(
            "Drop a PDF, screenshot, Office file or text document here.\n\nSelect text in the preview to copy just that excerpt."
        )
        right.addWidget(self.preview)
        self.stats = label("")
        self.stats.setWordWrap(True)
        right.addWidget(self.stats)
        row(
            right,
            button("Export…", self.save),
            button("Copy selection", self.copy_selection),
            button("Copy preview", self.copy, True),
        ).insertStretch(1)
        self.list.currentRowChanged.connect(self.changed)
        for w in (self.range, self.search):
            w.textChanged.connect(self.refresh)
        self.fmt.currentTextChanged.connect(self.refresh)
        self.merge.toggled.connect(self.changed)
        QShortcut(QKeySequence.StandardKey.Open, self, activated=self.browse)
        QShortcut(
            QKeySequence.StandardKey.Paste, self.preview, activated=self.paste
        ).setContext(Qt.ShortcutContext.WidgetShortcut)
        self.add(files)

    def changed(self, *_):
        self.range.clear()
        self.range.setEnabled(not self.merge.isChecked())
        self.refresh()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add(
            [url.toLocalFile() for url in e.mimeData().urls() if url.isLocalFile()]
        )

    def browse(self):
        self.add(
            QFileDialog.getOpenFileNames(
                self,
                "Add documents",
                "",
                "Documents ("
                + " ".join("*." + x for x in sorted(FORMATS))
                + ");;All files (*)",
            )[0]
        )

    def original(self):
        i = self.list.currentRow()
        if i not in self.docs:
            return
        path = Path(self.list.item(i).toolTip())
        ext = path.suffix[1:].lower()
        if ext not in IMAGES | {"pdf"}:
            return self.feedback.setText("Original preview supports PDFs and images.")
        dialog = QDialog(self)
        dialog.setWindowTitle(path.name)
        dialog.resize(800, 720)
        layout = QVBoxLayout(dialog)
        page = QSpinBox()
        parts = self.docs[i]["parts"]
        page.setRange(parts[0]["number"], parts[-1]["number"])
        page.setPrefix("Page ")
        first = self.range.text().split(",")[0].split("-")[0]
        if first.isdecimal():
            page.setValue(int(first))
        layout.addWidget(page)
        scroll = QScrollArea()
        pic = QLabel()
        scroll.setWidget(pic)
        layout.addWidget(scroll)

        def show_page():
            try:
                pix = QPixmap()
                if ext == "pdf":
                    n = str(page.value())
                    data = subprocess.check_output(
                        [
                            "/usr/bin/pdftoppm",
                            "-png",
                            "-singlefile",
                            "-scale-to",
                            "1250",
                            "-f",
                            n,
                            "-l",
                            n,
                            str(path),
                        ],
                        timeout=12,
                    )
                    pix.loadFromData(data)
                else:
                    from PIL import Image, ImageQt

                    with Image.open(path) as im:
                        im.seek(page.value() - 1)
                        pix = QPixmap.fromImage(ImageQt.ImageQt(im.convert("RGBA")))
                if pix.isNull():
                    raise ValueError("Cannot preview this page")
                pic.setPixmap(
                    pix.scaledToWidth(745, Qt.TransformationMode.SmoothTransformation)
                )
            except Exception as e:
                pic.setText(str(e))
            pic.adjustSize()

        page.valueChanged.connect(show_page)
        show_page()
        dialog.exec()

    def vision(self):
        i = self.list.currentRow()
        if i not in self.docs or self.merge.isChecked():
            return self.feedback.setText("Select a single PDF or image first.")
        p = Path(self.list.item(i).toolTip())
        if p.suffix[1:].lower() not in IMAGES | {"pdf"}:
            return self.feedback.setText("Vision requires a PDF or image.")
        parts = self.docs[i]["parts"]
        spec = self.range.text().strip()
        if not spec and len(parts) == 1:
            spec = "1"
        if not spec.isdecimal() or not 1 <= int(spec) <= len(parts):
            return self.feedback.setText("Enter one page number in the page filter.")
        n = parts[int(spec) - 1]["number"]
        self.queue.append((p, "vision", self.private.isChecked(), str(n)))
        if self.worker is None:
            self.start_next()

    def paste(self):
        im = QApplication.clipboard().image()
        if im.isNull():
            return self.feedback.setText("Copy an image first.")
        dest = Path(self.temp.name) / f"Clipboard-{len(self.inputs) + 1}.png"
        if im.save(str(dest)):
            self.add([dest])

    def add(self, files):
        for f in files:
            p = Path(f).resolve()
            self.inputs.add(p)
            self.queue.append(
                (p, self.mode.currentText().lower(), self.private.isChecked())
            )
        if self.worker is None:
            self.start_next()

    def start_next(self):
        self.worker = None
        if not self.queue:
            return
        path, mode, private, *selection = self.queue.pop(0)
        w = self.worker = Worker(path, mode, private, *selection)
        w.progress.connect(self.progress)
        w.ready.connect(self.accept_doc)
        w.failed.connect(self.failure)
        w.finished.connect(self.start_next)
        w.start()

    def failure(self, err):
        QMessageBox.warning(self, "Could not parse document", err)

    def progress(self, msg):
        self.feedback.setText(
            (
                "Local vision · "
                if self.worker and self.worker.args[1] == "vision"
                else ""
            )
            + f"Reading {msg} · {len(self.queue)} queued"
        )

    def accept_doc(self, d):
        i = self.list.count()
        self.docs[i] = d
        is_vision = self.worker.args[1] == "vision"
        title = f"Vision · {d['parts'][0]['label']} · " if is_vision else ""
        self.list.addItem(title + d["source"])
        if is_vision:
            self.search.clear()
        self.list.item(i).setToolTip(str(self.worker.args[0]))
        self.list.setCurrentRow(i)
        self.feedback.setText(f"Ready · {len(d['parts'])} sections")

    def clear(self):
        if self.worker:
            return self.feedback.setText("Wait for extraction to finish.")
        self.docs.clear()
        self.list.clear()
        self.refresh()

    def purge(self):
        if self.worker:
            return self.feedback.setText("Wait for extraction to finish.")
        clear_cache()
        self.feedback.setText("Document cache cleared.")

    def refresh(self, *_):
        self.preview.clear()
        self.stats.clear()
        i = self.list.currentRow()
        if i not in self.docs:
            return
        try:
            docs = [
                select(d, self.range.text(), self.search.text())
                for d in (
                    self.docs.values() if self.merge.isChecked() else [self.docs[i]]
                )
            ]
        except ValueError as e:
            return self.stats.setText(str(e))
        parts = [p for d in docs for p in d["parts"]]
        if not parts:
            return self.stats.setText("No matching sections.")
        text = render(docs, self.fmt.currentText().lower())
        self.preview.setPlainText(text)
        info = f"{len(parts)} sections   ·   {len(text):,} characters   ·   ~{(len(text) + 3) // 4:,} tokens"
        if any("low confidence" in p["method"] for p in parts):
            info += "   ·   Low OCR confidence — check original"
        elif any(p["method"] == "OCR" for p in parts):
            info += "   ·   Check OCR for errors"
        if len(text) > 10000:
            info += "\nLong paste — ChatGPT may turn it into an attachment."
        self.stats.setText(info)

    def copy_selection(self):
        c = self.preview.textCursor()
        if not c.hasSelection():
            return self.feedback.setText("Select text in the preview first.")
        self.preview.copy()
        self.feedback.setText("Selection copied.")

    def copy(self):
        t = self.preview.toPlainText()
        if t:
            QApplication.clipboard().setText(t)
            self.feedback.setText("Preview copied.")

    def save(self):
        if not self.preview.toPlainText():
            return
        name = QFileDialog.getSaveFileName(
            self,
            "Export",
            "extract." + ["md", "txt", "txt", "json"][self.fmt.currentIndex()],
        )[0]
        if not name:
            return
        try:
            if Path(name).resolve() in self.inputs:
                raise ValueError("Choose a different file from the original.")
            Path(name).write_text(self.preview.toPlainText(), encoding="utf8")
            self.feedback.setText("Saved.")
        except Exception as e:
            self.failure(str(e))

    def closeEvent(self, event):
        if self.worker:
            self.feedback.setText("Wait for extraction to finish.")
            event.ignore()
        else:
            self.temp.cleanup()


def launch(files, private):
    app = QApplication([])
    w = Window(files, private)
    w.show()
    return app.exec()
