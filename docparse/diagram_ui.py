"""Review one diagram at a time. Only explicit approvals change the document."""

from collections import defaultdict
from threading import Event

from .soft_ui import finish, STYLE
from PySide6.QtCore import QPointF, QRectF, Qt, QThread
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
)

from . import tadpole


class Reader(QThread):
    def __init__(self, image, parent):
        super().__init__(parent)
        self.png = image
        self.cancel = Event()
        self.text = self.error = ""

    def run(self):
        try:
            self.text = tadpole.extract_graph(self.png, self.cancel)
        except Exception as exc:
            self.error = str(exc)


class Canvas(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("white"))
        self.setMinimumSize(240, 180)

    def fit(self):
        bounds = self.scene().itemsBoundingRect().adjusted(-18, -18, 18, 18)
        self.scene().setSceneRect(bounds)
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def wheelEvent(self, event):
        k = 1.18 if event.angleDelta().y() > 0 else 1 / 1.18
        if 0.015 < self.transform().m11() * k < 12:
            self.scale(k, k)

    def show_png(self, png):
        self.scene().clear()
        pix = QPixmap()
        pix.loadFromData(png)
        self.scene().addPixmap(pix).setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
        )
        self.fit()

    def draw(self, graph):
        scene = self.scene()
        scene.clear()
        # Rank by shortest path from roots, including disconnected cycles.
        children = defaultdict(list)
        incoming = set()
        for a, b, *_ in graph.edges:
            if a != b:
                children[a].append(b)
                incoming.add(b)
        levels = {}
        queue = [(a, 0) for a in graph.nodes if a not in incoming]
        while len(levels) < len(graph.nodes):
            if not queue:
                queue.append((next(k for k in graph.nodes if k not in levels), 0))
            a, l = queue.pop(0)
            if a in levels:
                continue
            levels[a] = l
            queue.extend((b, l + 1) for b in children[a])
        rows = defaultdict(list)
        for k, l in levels.items():
            rows[l].append(k)
        pos = {
            k: QPointF((i - (len(row) - 1) / 2) * 206, l * 136)
            for l, row in rows.items()
            for i, k in enumerate(row)
        }
        pen = QPen(QColor("#587793"), 2)

        def label(text, center, color, size=10):
            item = scene.addSimpleText(text, QFont("Noto Sans", size))
            item.setBrush(QColor(color))
            item.setPos(center - item.boundingRect().center())

        for a, b, arrow, caption, dashed in graph.edges:
            pen.setStyle(Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
            p, q = pos[a], pos[b]
            if a == b:
                start = p + QPointF(30, -29)
                end = p + QPointF(-30, -29)
                path = QPainterPath(start)
                path.cubicTo(p + QPointF(100, -95), p + QPointF(-100, -95), end)
            else:
                dy = q.y() - p.y()
                dx = q.x() - p.x()
                shift = (
                    QPointF(0, 29 if dy > 0 else -29)
                    if dy
                    else QPointF(83 if dx > 0 else -83, 0)
                )
                start, end = p + shift, q - shift
                path = QPainterPath(start)
                if not dy or abs(dy) > 140:
                    bend = (
                        QPointF(0, -110 if dx > 0 else 110)
                        if not dy
                        else QPointF(140 if dy > 0 else -140, 0)
                    )
                    path.quadTo((p + q) / 2 + bend, end)
                else:
                    mid = QPointF(0, dy * 0.28)
                    path.cubicTo(start + mid, end - mid, end)
            scene.addPath(path, pen)
            if arrow:
                u = end - path.pointAtPercent(0.98)
                u *= 11 / max(0.001, u.manhattanLength())
                v = QPointF(-u.y(), u.x()) * 0.48
                scene.addPolygon(
                    QPolygonF([end, end - u + v, end - u - v]), pen, pen.color()
                )
            if caption:
                label(
                    caption[:27],
                    path.pointAtPercent(0.5) + QPointF(0, -10),
                    "#815329",
                    9,
                )
        for k, p in pos.items():
            kind, title = graph.nodes[k]
            rect = QRectF(p.x() - 83, p.y() - 29, 166, 58)
            shape = QPainterPath()
            if kind in ("circle", "ellipse", "initial", "final"):
                shape.addEllipse(rect)
            else:
                shape.addRoundedRect(rect, 10, 10)
            scene.addPath(shape, QPen(QColor("#4275ab"), 1.7), QColor("#edf5ff"))
            label(k + " · " + kind, p + QPointF(0, -11), "#40688d", 8)
            label(
                title if len(title) <= 19 else title[:18] + "…",
                p + QPointF(0, 9),
                "#102e50",
            )
        self.fit()


class DiagramDialog(QDialog):
    def __init__(self, parent, path, part):
        super().__init__(parent)
        self.path = path
        self.part = part
        self.worker = None
        self.setWindowTitle(f"Tadpole · {path.name} · {part['label']}")
        self.resize(1100, 765)
        layout = QVBoxLayout(self)

        def row(*widgets):
            box = QHBoxLayout()
            for widget in widgets:
                box.addWidget(widget)
            layout.addLayout(box)

        self.options = tadpole.regions(path, part["number"])
        if not self.options:
            raise ValueError("No supported images in this section.")
        self.region = QComboBox()
        self.region.addItems(list(self.options))
        if len(self.options) > 1 and "Whole page" in self.options:
            self.region.setCurrentIndex(1)
        self.run = QPushButton("Extract with Tadpole 0.8B")
        self.run.setObjectName("main")
        self.run.clicked.connect(self.start)
        self.fit = QPushButton("Fit both")
        self.fit.clicked.connect(lambda: (self.original.fit(), self.graph.fit()))
        row(QLabel(part["label"]), self.region, self.run, self.fit)
        layout.addWidget(
            QLabel(
                "Original and reconstruction · Scroll to zoom, drag to pan. Verify labels and arrow directions."
            )
        )
        split = QSplitter(Qt.Orientation.Horizontal)
        self.original = Canvas()
        self.graph = Canvas()
        split.addWidget(self.original)
        split.addWidget(self.graph)
        split.setSizes([500, 500])
        layout.addWidget(split, 3)
        layout.addWidget(
            QLabel(
                "Graph text · Edit node and edge lines to correct the preview. Only approved text enters the prompt."
            )
        )
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(
            'node n1 box "Start"\nnode n2 box "Finish"\nedge n1 n2'
        )
        layout.addWidget(self.editor, 1)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.remove = QPushButton("Remove from prompt")
        self.remove.clicked.connect(self.discard)
        self.close_button = QPushButton("Cancel")
        self.close_button.clicked.connect(self.reject)
        self.include = QPushButton("Include in prompt")
        self.include.setObjectName("main")
        self.include.clicked.connect(self.approve)
        row(self.remove, self.close_button, self.include)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.editor.textChanged.connect(self.preview)
        self.region.currentTextChanged.connect(self.load)
        self.drafts = {}
        self.key = None
        if not self.parent():
            self.setStyleSheet(STYLE)
        finish(self)
        self.load()

    def load(self):
        if self.key is not None:
            self.drafts[self.key] = self.editor.toPlainText()
        self.key = self.region.currentText()
        saved = self.part.get("diagrams", {})
        self.remove.setEnabled(self.key in saved)
        self.editor.setPlainText(self.drafts.get(self.key, saved.get(self.key, "")))
        self.preview()
        try:
            self.png = tadpole.source_png(
                self.path, self.part["number"], self.options[self.key]
            )
            self.original.show_png(self.png)
            self.run.setEnabled(True)
        except Exception as e:
            self.original.scene().clear()
            self.info.setText(str(e))
            self.run.setEnabled(False)
            self.include.setEnabled(False)

    def start(self):
        if self.worker:
            return
        self.worker = Reader(self.png, self)
        for w in [self.region, self.run, self.editor, self.remove, self.include]:
            w.setEnabled(False)
        self.info.setText("Reading locally… Cancel stops the worker.")
        self.worker.finished.connect(self.finished_read)
        self.worker.start()

    def finished_read(self):
        w, self.worker = self.worker, None
        if w.cancel.is_set():
            self.reject()
            return
        for x in [self.region, self.run, self.editor]:
            x.setEnabled(True)
        self.remove.setEnabled(self.key in self.part.get("diagrams", {}))
        if not w.error:
            self.editor.setPlainText(w.text)
        self.preview()
        if w.error:
            self.info.setText(w.error)
        w.deleteLater()

    def preview(self):
        self.graph.scene().clear()
        self.include.setEnabled(False)
        text = self.editor.toPlainText()
        if not text.strip():
            self.info.setText(
                "Select an image and run extraction. Nothing is added automatically."
            )
            return
        try:
            graph = tadpole.parse(text)
            self.graph.draw(graph)
        except ValueError as e:
            self.info.setText(str(e))
            return
        self.info.setText(
            f"{len(graph.nodes)} nodes · {len(graph.edges)} connections · Layout is approximate. Check the full text below the graph."
        )
        self.include.setEnabled(self.worker is None)

    def approve(self):
        if self.include.isEnabled():
            self.part.setdefault("diagrams", {})[self.key] = (
                self.editor.toPlainText().strip()
            )
            self.accept()

    def discard(self):
        if not self.worker:
            self.part.get("diagrams", {}).pop(self.key, None)
            if not self.part.get("diagrams"):
                self.part.pop("diagrams", None)
            self.accept()

    def reject(self):
        if self.worker:
            self.worker.cancel.set()
            self.info.setText("Stopping Tadpole…")
            return
        super().reject()

    def closeEvent(self, event):
        if self.worker:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
