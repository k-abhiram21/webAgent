import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QThread, QTimer, Signal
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QInputDialog,
    QVBoxLayout,
    QWidget,
)

from .chunks import units
from .core import IMAGES, clear_cache, extract, pages, render, select
from .picker import choose_files, configured_root
from .smart import priority_pages, report, supplement

STYLE = """
QWidget {background:#f4f5fa;color:#191e36;font:13px 'Noto Sans'}
QTabWidget::pane {border:0;border-top:1px solid #dce1ee}
QTabBar::tab {padding:13px 23px;color:#56617b;font-weight:600;border-bottom:3px solid transparent}
QTabBar::tab:selected {color:#4944cf;border-bottom-color:#4944cf;background:white}
QTabBar::tab:hover:!selected {background:#e9ebf7}
QWidget#card {background:#ffffff;border:1px solid #dce1ee;border-radius:14px}
QLabel,QCheckBox {background:transparent}
QLabel#brand {font-size:19px;font-weight:bold;letter-spacing:-.5px}
QLabel#minor {color:#56617b;font-size:12px}
QLabel#state,QLabel#notice {color:#096955;background:#e1f6ef;font-weight:600;border-radius:7px;padding:7px}
QLabel#warning {color:#8f401a;background:#fff0dc;border-radius:7px;padding:7px}
QLabel#eyebrow {color:#4944cf;font-size:11px;letter-spacing:1px;font-weight:bold}
QListWidget,QPlainTextEdit,QLineEdit,QComboBox,QSpinBox,QPushButton {background:#fff;border:1px solid #dce1ee;border-radius:8px;padding:7px;selection-background-color:#dfdfff;selection-color:#20204c}
QListWidget,QPlainTextEdit {background:#f7f8fc;padding:10px}
QListWidget::item {padding:9px 4px;border-radius:6px}
QListWidget::item:selected {background:#e5e5ff;color:#34309f}
QPushButton {font-weight:600;padding:8px 12px}
QPushButton:hover,QPushButton:focus,QPlainTextEdit:focus,QLineEdit:focus,QComboBox:focus {border-color:#7167ed}
QPushButton:checked,QCheckBox:checked {color:#096955;font-weight:600}
QPushButton:checked {background:#dcf6ed;border-color:#a6dfcc}
QPushButton#main {background:#4944cf;color:white;border:1px solid #4944cf}
QPushButton#main:hover {background:#3933ae}
QPushButton:disabled,QPushButton#main:disabled,QLineEdit:disabled {background:#eff1f7;color:#78829b;border-color:#e5e8f0}
QCheckBox::indicator {background:white;border:1px solid #96a0b7;border-radius:4px;width:14px;height:14px}
QCheckBox::indicator:checked {background:#4944cf;border:3px solid #cbc8ff;width:10px;height:10px}
QProgressBar {border:0;background:#e0e3ee;border-radius:3px}
QProgressBar::chunk {background:#4944cf;border-radius:3px}
"""


class Worker(QThread):
    progress = Signal(str)
    count = Signal(int, int)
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
                    path,
                    spec,
                    mode=mode,
                    private=private,
                    progress=self.progress.emit,
                    on_count=self.count.emit,
                )
            )
        except Exception as e:
            self.failed.emit(str(e))


class Window(QMainWindow):
    def __init__(self, files=(), private=False):
        super().__init__()
        self.setWindowTitle("WebAgent")
        self.resize(1110, 720)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)
        self.temp = TemporaryDirectory()
        self.docs = {}
        self.queue = []
        self.worker = None
        self.inputs = set()
        root = QWidget()
        self.tabs = QTabWidget()
        self.tabs.addTab(root, "Documents")
        self.setCentralWidget(self.tabs)
        from .panel import Panel

        self.relay = Panel(composer=self)
        self.tabs.addTab(self.relay, "Study relay")
        for index in (0, 1):
            QShortcut(
                f"Ctrl+{index + 1}",
                self,
                activated=lambda i=index: self.tabs.setCurrentIndex(i),
            )
            self.tabs.setTabToolTip(index, f"Ctrl+{index + 1}")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        def card(stretch):
            group = QWidget()
            group.setObjectName("card")
            layout.addWidget(group, stretch)
            column = QVBoxLayout(group)
            column.setContentsMargins(16, 16, 16, 16)
            column.setSpacing(9)
            return column

        left, right = card(0), card(1)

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

        left.addWidget(label("WebAgent", False))
        self.source_title = label("LOCAL DOCUMENTS")
        self.source_title.setObjectName("eyebrow")
        left.addWidget(self.source_title)
        row(
            left,
            button("+ Add files", self.browse, True),
            button("Paste image", self.paste),
        )
        self.mode = QComboBox()
        self.mode.addItems(["Smart", "Fast", "Text", "OCR", "Layout", "Advanced"])
        row(left, label("PDF mode for new files"), self.mode)
        self.private = QCheckBox("Skip cache for new files")
        self.private.setChecked(private)
        left.addWidget(self.private)
        self.list = QListWidget()
        self.list.setFixedWidth(280)
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left.addWidget(self.list)
        self.merge = QCheckBox("Include all files")
        self.merge.setChecked(True)
        left.addWidget(self.merge)
        left.addWidget(button("Remove selected file", self.remove_selected))
        row(
            left,
            button("Quality report…", self.quality_report),
            button("Diagram…", self.diagram),
        )
        self.engine = QComboBox()
        self.engine.addItem("GLM-OCR · text & math", "vision")
        self.engine.addItem("Gemma · diagrams", "gemma")
        row(left, label("Vision"), self.engine)
        left.addWidget(button("Read page with local vision", self.vision))

        row(left, button("Clear list", self.clear), button("Clear cache", self.purge))
        self.meter = QProgressBar()
        self.meter.setFixedHeight(6)
        self.meter.setTextVisible(False)
        self.meter.hide()
        left.addWidget(self.meter)
        self.feedback = label("Drop files anywhere to begin")
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setObjectName("notice")
        self.feedback.setWordWrap(True)
        self.feedback.setFixedWidth(280)
        left.addWidget(self.feedback)
        row(
            right,
            label("Your prompt", False),
            button("Use in Study relay →", self.to_relay),
        ).insertStretch(1)
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(
            "What should the chat do with these documents? Leave blank to copy just the text."
        )
        self.prompt.setFixedHeight(84)
        right.addWidget(self.prompt)
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.refresh)
        self.prompt.textChanged.connect(lambda: self.delay.start(200))
        self.fmt = QComboBox()
        self.fmt.addItems(["Markdown", "Text", "Compact", "JSON"])
        row(
            right,
            label("Message preview", False),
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
        self.preview.setAccessibleName("Message preview")
        self.preview.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        self.preview.setPlaceholderText(
            "Drop a PDF, screenshot, Office file or text document here.\n\nSelect text in the preview to copy just that excerpt."
        )
        right.addWidget(self.preview, 1)
        self.stats = label("")
        self.stats.setWordWrap(True)
        self.stats.setMinimumHeight(44)
        right.addWidget(self.stats)
        self.copy_button = button("Copy full message", self.copy, True)
        self.parts_button = button("Copy in parts…", self.copy_parts)
        self.export_button = button("Export…", self.save)
        self.selection_button = button("Copy selection", self.copy_selection)
        row(
            right,
            self.export_button,
            self.selection_button,
            self.parts_button,
            self.copy_button,
        ).insertStretch(1)
        QShortcut(
            "Ctrl+Return",
            root,
            activated=self.copy_button.click,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self.copy_button.setToolTip(
            "Copy your prompt and the full text shown below (Ctrl+Enter)"
        )
        self.payload = ""
        self.refresh()
        self.list.currentRowChanged.connect(self.changed)
        for w in (self.range, self.search):
            w.textChanged.connect(self.refresh)
        self.fmt.currentTextChanged.connect(self.refresh)
        self.merge.toggled.connect(self.changed)
        QShortcut(
            QKeySequence.StandardKey.Open,
            root,
            activated=self.browse,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        QShortcut(
            QKeySequence.StandardKey.Paste, self.preview, activated=self.paste
        ).setContext(Qt.ShortcutContext.WidgetShortcut)
        self.prompt.setPlainText(os.environ.pop("WEBAGENT_INITIAL_PROMPT", ""))
        self.add(files)

    def diagram(self):
        from .diagram_ui import DiagramDialog

        i = self.list.currentRow()
        if self.worker or i not in self.docs:
            return self.feedback.setText("Select a parsed file first.")
        parts = self.docs[i]["parts"]
        index = 0
        if len(parts) > 1:
            spec = self.range.text().strip()
            if spec.isdecimal() and 1 <= int(spec) <= len(parts):
                index = int(spec) - 1
            else:
                n, ok = QInputDialog.getInt(
                    self, "Select diagram", "Page, slide or frame", 1, 1, len(parts)
                )
                if not ok:
                    return
                index = n - 1
        try:
            dialog = DiagramDialog(
                self, Path(self.list.item(i).toolTip()), parts[index]
            )
        except Exception as e:
            return self.failure(str(e))
        if dialog.exec():
            self.refresh()
            self.feedback.setText(
                f"Diagram selection updated · {parts[index]['label']}"
            )
        dialog.deleteLater()

    def to_relay(self):
        self.refresh()
        if self.worker or (self.docs and not self.payload):
            return self.feedback.setText("Wait for a valid document preview first.")
        relay = self.relay
        if not relay.ask.isEnabled():
            self.tabs.setCurrentWidget(relay)
            relay.note.setText("Finish this turn or choose New chat before importing.")
            return
        files = []
        for i in self.docs:
            if self.merge.isChecked() or i == self.list.currentRow():
                path = Path(self.list.item(i).toolTip())
                if relay.root and path.is_relative_to(relay.root) and path not in files:
                    files.append(path)
        question = self.prompt.toPlainText().strip()
        if len(question.encode("utf-16-le")) // 2 > relay.question.maxLength():
            return self.feedback.setText(
                "Shorten the question before using Study relay."
            )
        relay.select_files(files)
        relay.question.setText(question)
        relay.attach.setChecked(bool(self.payload))
        self.tabs.setCurrentWidget(relay)
        relay.note.setText(
            "Review the notes folder and question, then Ask. Only files under the folder are available to tools."
        )
        relay.question.setFocus()

    def changed(self, *_):
        self.range.clear()
        self.range.setEnabled(len(self.docs) <= 1 or not self.merge.isChecked())
        self.refresh()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add(
            [url.toLocalFile() for url in e.mimeData().urls() if url.isLocalFile()]
        )

    def browse(self):
        self.add(choose_files(self, configured_root()))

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

    def quality_report(self):
        i = self.list.currentRow()
        if self.worker or i not in self.docs:
            return self.feedback.setText("Select a parsed PDF first.")
        doc = self.docs[i]
        if not any("quality" in part for part in doc["parts"]):
            return self.feedback.setText("Add a PDF in Smart mode for image analysis.")
        dialog = QDialog(self)
        engine = self.engine.currentData()
        dialog.setWindowTitle("Extraction quality · " + doc["source"])
        dialog.resize(710, 540)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit(report(doc))
        text.setReadOnly(True)
        layout.addWidget(text, 1)
        layout.addWidget(
            QLabel(
                f"Append {self.engine.currentText()} to selected pages. This can take minutes."
            )
        )
        spec = QLineEdit()
        spec.setPlaceholderText("Page numbers, e.g. 3, 95-97")
        selection = QHBoxLayout()
        selection.addWidget(spec, 1)
        priority = priority_pages(doc, engine)
        if priority:
            fill = QPushButton(f"Select {len(priority)} priority pages")
            fill.clicked.connect(lambda: spec.setText(",".join(priority)))
            selection.addWidget(fill)
        layout.addLayout(selection)
        action = QPushButton("Add local vision to these pages")
        layout.addWidget(action)

        def run():
            try:
                if not spec.text().strip():
                    raise ValueError("Enter pages to process.")
                ids = pages(spec.text(), len(doc["parts"]))
                ids = [
                    str(n)
                    for n in ids
                    if engine not in doc["parts"][n - 1].get("vision_engines", [])
                ]
                if not ids:
                    raise ValueError("Vision already added for these pages.")
            except ValueError as e:
                QMessageBox.warning(dialog, "Select pages", str(e))
                return
            dialog.accept()
            path = Path(self.list.item(i).toolTip())
            self.queue.append(
                (path, engine, self.private.isChecked(), ",".join(ids), i)
            )
            self.start_next()

        action.clicked.connect(run)
        dialog.exec()

    def vision(self):
        i = self.list.currentRow()
        if i not in self.docs:
            return self.feedback.setText("Select a single PDF or image first.")
        p = Path(self.list.item(i).toolTip())
        if p.suffix[1:].lower() not in IMAGES | {"pdf"}:
            return self.feedback.setText("Vision requires a PDF or image.")
        parts = self.docs[i]["parts"]
        spec = self.range.text().strip()
        if not spec and len(parts) == 1:
            spec = "1"
        if not spec.isdecimal() or not 1 <= int(spec) <= len(parts):
            return self.feedback.setText(
                "Uncheck Include all files and enter one page number for vision."
            )
        n = parts[int(spec) - 1]["number"]
        self.queue.append(
            (p, self.engine.currentData(), self.private.isChecked(), str(n))
        )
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
        self.meter.hide()
        if not self.queue:
            self.changed()
            return
        self.refresh()
        path, mode, private, *selection = self.queue.pop(0)
        w = self.worker = Worker(path, mode, private, *selection[:1])
        w.target = selection[1] if len(selection) > 1 else None
        self.meter.setRange(0, 0)
        self.meter.show()
        self.feedback.setText(f"Opening {path.name[:34]}…")
        w.count.connect(self.update_count)
        w.progress.connect(self.progress)
        w.ready.connect(self.accept_doc)
        w.failed.connect(self.failure)
        w.finished.connect(self.start_next)
        w.start()

    def failure(self, err):
        self.feedback.setText("Could not read document. Check the file and mode.")
        QMessageBox.warning(self, "Could not parse document", err)

    def update_count(self, current, total):
        self.meter.setRange(0, total)
        self.meter.setValue(current)

    def progress(self, msg):
        if self.worker:
            self.stats.setText(
                f"Reading {self.worker.args[0].name}  ·  {msg}  ·  {len(self.queue)} queued"
            )
        self.feedback.setText(
            (
                "Local vision · "
                if self.worker and self.worker.args[1] in ("vision", "gemma")
                else ""
            )
            + f"Reading {msg} · {len(self.queue)} queued"
        )

    def accept_doc(self, d):
        if self.worker.target is not None:
            supplement(self.docs[self.worker.target], d, self.worker.args[1])
            self.feedback.setText("Local vision added. Verify against original.")
            return
        i = self.list.count()
        self.docs[i] = d
        is_vision = self.worker.args[1] in ("vision", "gemma")
        model = "Gemma" if self.worker.args[1] == "gemma" else "GLM-OCR"
        title = f"{model} · {d['parts'][0]['label']} · " if is_vision else ""
        self.list.addItem(title + d["source"])
        if is_vision:
            self.search.clear()
        self.list.item(i).setToolTip(str(self.worker.args[0]))
        self.list.setCurrentRow(i)
        self.feedback.setText(f"Ready · {len(d['parts'])} sections")

    def remove_selected(self):
        i = self.list.currentRow()
        if self.worker or i not in self.docs:
            return
        del self.docs[i]
        self.docs = dict(enumerate(self.docs.values()))
        self.list.takeItem(i)
        self.changed()
        self.feedback.setText(
            f"{len(self.docs)} files remaining"
            if self.docs
            else "Drop files anywhere to begin"
        )

    def clear(self):
        if self.worker:
            return self.feedback.setText("Wait for extraction to finish.")
        self.docs.clear()
        self.list.clear()
        self.feedback.setText("Drop files anywhere to begin")
        self.refresh()

    def purge(self):
        if self.worker:
            return self.feedback.setText("Wait for extraction to finish.")
        clear_cache()
        self.feedback.setText("Document cache cleared.")

    def refresh(self, *_):
        self.delay.stop()
        self.source_title.setText(f"LOCAL DOCUMENTS   /   {len(self.docs)}")
        self.payload = ""
        self.document_text = ""
        for b in (
            self.copy_button,
            self.export_button,
            self.selection_button,
            self.parts_button,
        ):
            b.setEnabled(False)
        self.preview.clear()
        self.stats.clear()
        if self.worker or self.queue:
            self.stats.setText(
                "Extracting locally… Copy will be available when all files are processed."
            )
            return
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
        docs = [d for d in docs if d["parts"]]
        fmt = self.fmt.currentText().lower()
        prompt = self.prompt.toPlainText().strip()
        text = render(docs, fmt)
        self.document_text = text
        if prompt:
            if fmt == "json":
                text = json.dumps(
                    {"prompt": prompt, "documents": docs}, ensure_ascii=False, indent=2
                )
            else:
                text = prompt + "\n\n--- Documents ---\n\n" + text
        self.payload = text
        for b in (
            self.copy_button,
            self.export_button,
            self.selection_button,
            self.parts_button,
        ):
            b.setEnabled(True)
        filtered = (
            self.range.text().strip()
            or self.search.text().strip()
            or (not self.merge.isChecked() and len(self.docs) > 1)
        )
        self.copy_button.setText("Copy filtered" if filtered else "Copy full message")
        self.preview.setPlainText(text)
        info = f"{len(docs)} files   ·   {len(parts)} sections   ·   {len(text):,} characters   ·   ~{(len(text) + 3) // 4:,} tokens"
        visuals = sum(bool(p.get("quality", {}).get("images")) for p in parts)
        if visuals:
            info += f"\n{visuals} pages with images · Check code and diagrams in Quality report."
        if any("low confidence" in p["method"] for p in parts):
            info += "   ·   Low OCR confidence — check original"
        elif any(p["method"] == "OCR" for p in parts):
            info += "   ·   Check OCR for errors"
        if units(text) > 10000:
            info += "\nLong message. Use Copy in parts for smaller pastes."
        missing = sum(not p["text"].strip() for p in parts)
        if missing:
            info += f"\n{missing} sections have no readable text. Check the originals."
        count = sum(len(p.get("diagrams", {})) for p in parts)
        if count:
            info += f"\n{count} approved diagram(s) · Diagram… to edit or remove"
        self.stats.setText(
            info.replace("1 files   ·", "1 file   ·", 1) if len(docs) == 1 else info
        )

    def copy_parts(self):
        from .parts_dialog import PartsDialog

        if self.delay.isActive():
            self.refresh()
        if self.payload:
            dialog = PartsDialog(self, self.payload)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    def copy_selection(self):
        c = self.preview.textCursor()
        if not c.hasSelection():
            return self.feedback.setText("Select text in the preview first.")
        self.preview.copy()
        self.feedback.setText("Selection copied.")

    def copy(self):
        if self.delay.isActive():
            self.refresh()
        t = self.payload
        if t:
            QApplication.clipboard().setText(t)
            self.feedback.setText(f"Copied {len(t):,} characters as plain text.")

    def save(self):
        if self.delay.isActive():
            self.refresh()
        if not self.payload:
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
            Path(name).write_text(self.payload, encoding="utf8")
            self.feedback.setText("Saved.")
        except Exception as e:
            self.failure(str(e))

    def closeEvent(self, event):
        if self.worker:
            self.feedback.setText("Wait for extraction to finish.")
            event.ignore()
        else:
            self.relay.close()
            self.temp.cleanup()


def launch(files, private, relay=False):
    app = QApplication([])
    w = Window(files, private)
    if relay:
        w.relay.question.setText(w.prompt.toPlainText())
        w.tabs.setCurrentWidget(w.relay)
    w.show()
    return app.exec()
