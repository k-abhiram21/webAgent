"""Visual treatment for the native Qt controls. Input and layout stay native."""

from PySide6.QtCore import (
    QStandardPaths,
    QSettings,
    QEvent,
    QEasingCurve,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QGraphicsEffect,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStyle,
    QWidget,
)

STYLE = """
QWidget {background:#e8e8e8;color:#3f3f46;font:13px 'Noto Sans'}
QTabWidget::pane {border:0;border-top:1px solid #d0d0d0}
QTabBar::tab {padding:13px 23px;color:#52525b;font-weight:600;border-bottom:3px solid transparent}
QTabBar::tab:selected {color:#5242a5;border-bottom-color:#7b68ee;background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #d4d4d6,stop:0.18 #e8e8e8,stop:1 #eeeeee)}
QTabBar::tab:hover:!selected {background:#efefef}
QTabBar::tab:selected:focus {color:#463596;border-bottom:3px solid #604bd0;background:#dfdfe4}
QWidget#card {background:#e8e8e8;border:1px solid #f3f3f3;border-bottom-color:#dadadc;border-right-color:#dadadc;border-radius:20px}
QLabel,QCheckBox {background:transparent}
QLabel#brand {font-size:19px;font-weight:bold;letter-spacing:-.5px}
QLabel#minor {color:#52525b;font-size:12px}
QLabel#state,QLabel#notice {color:#235e54;font-weight:600;border-radius:10px;padding:7px}
QLabel#state {background:#c8e0f4;color:#38495a}
QLabel#warning {color:#863d27;background:#f5e0e8;border-radius:10px;padding:7px}
QLabel#eyebrow {color:#5242a5;font-size:11px;letter-spacing:1px;font-weight:bold}
QListWidget,QPlainTextEdit,QLineEdit,QComboBox,QSpinBox,QPushButton {background:#e8e8e8;border:1px solid transparent;border-radius:12px;padding:7px;selection-background-color:#c8e0f4;selection-color:#20204c}
QListWidget,QPlainTextEdit {padding:10px}
QComboBox::drop-down {width:20px;border:none}
QComboBox::down-arrow,QSpinBox::up-arrow,QSpinBox::down-arrow {image:none}
QSpinBox::up-button,QSpinBox::down-button {width:20px;border:none}
QPlainTextEdit,QLineEdit {placeholder-text-color:#64646e}
QListWidget::item {padding:9px 4px;border-radius:7px}
QListWidget::item:selected {background:#dedde2;color:#473998;border-left:3px solid #7b68ee}
QPushButton {background:transparent;font-weight:600;padding:8px 12px}
QPushButton:hover {color:#5242a5}
QPushButton:checked,QCheckBox:checked {color:#226054;font-weight:600}
QPushButton#main {color:#5242a5;font-size:14px;font-weight:bold}
QPushButton:disabled,QPushButton#main:disabled,QLineEdit:disabled {color:#797981}
QCheckBox::indicator {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #c8c8ca,stop:0.6 #e8e8e8,stop:1 #fff);border:1px solid #b2b2b8;border-radius:5px;width:14px;height:14px}
QCheckBox::indicator:checked {background:#7664db;border:3px solid #dad9df;width:10px;height:10px}
QCheckBox::indicator:focus {border-color:#674ece}
QProgressBar {border:0;background:#d0d0d0;border-radius:3px}
QProgressBar::chunk {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #7b68ee,stop:1 #9370db);border-radius:3px}
QScrollBar:vertical {background:transparent;width:10px;margin:2px}
QScrollBar::handle:vertical {background:#b1b1b7;min-height:20px;border-radius:3px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:none}
"""


def rounded(rect, radius):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def relief(painter, rect, radius, depth, inset=False, spread=8):
    """Layer offset contours to soften the top-left light and lower-right shade."""
    if depth <= 0:
        return
    painter.save()
    mask = rounded(rect, radius)
    if inset:
        painter.setClipPath(mask, Qt.ClipOperation.IntersectClip)
    painter.setPen(Qt.PenStyle.NoPen)
    for sign, color, opacity in (
        (-1, QColor("#ffffff"), 0.21),
        (1, QColor("#565664"), 0.068),
    ):
        for step in range(spread, 0, -1):
            shift = sign * step * 0.58
            pad = step * (0.55 if not inset else -0.54)
            edge = rect.adjusted(-pad, -pad, pad, pad).translated(shift, shift)
            layer = rounded(edge, radius + pad)
            if inset:
                layer.addRect(rect.adjusted(-spread, -spread, spread, spread))
            color.setAlphaF(
                depth * opacity * (1 - step / (spread + 1)) ** 1.25 * 8 / spread
            )
            painter.fillPath(layer, color)
    painter.restore()


class Surface(QWidget):
    """Paint card shadows behind the children without nesting Qt effects."""

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for child in self.findChildren(
            QWidget, "card", Qt.FindChildOption.FindDirectChildrenOnly
        ):
            if child.isVisible():
                relief(painter, QRectF(child.geometry()), 20, 1, spread=14)
        painter.end()


class Recess(QWidget):
    """Paint the inner rim above native scroll viewports without intercepting input."""

    def __init__(self, control):
        super().__init__(control)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        control.installEventFilter(self)
        self.setGeometry(control.rect())

    def eventFilter(self, control, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.setGeometry(control.rect())
            self.raise_()
        elif event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()
        return False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        control = self.parent()
        relief(painter, rect, 12, 1, True, spread=10)
        if isinstance(control, QComboBox):
            x, y = self.width() - 13, self.height() // 2
            painter.setPen(QPen(QColor("#52525b"), 1.6))
            painter.drawLine(x - 4, y - 2, x, y + 2)
            painter.drawLine(x, y + 2, x + 4, y - 2)
        if isinstance(control, QSpinBox):
            x, y = self.width() - 12, self.height() // 2
            painter.setPen(QPen(QColor("#52525b"), 1.5))
            for direction in (-1, 1):
                painter.drawLine(x - 3, y + direction * 4, x, y + direction * 7)
                painter.drawLine(x, y + direction * 7, x + 3, y + direction * 4)
        if control.hasFocus():
            painter.setPen(QPen(QColor("#7b68ee"), 2))
            painter.drawPath(rounded(rect.adjusted(1, 1, -1, -1), 11))
        painter.end()


def kde_reduced_motion():
    path = QStandardPaths.locate(
        QStandardPaths.StandardLocation.GenericConfigLocation, "kdeglobals"
    )
    if not path:
        return False
    settings = QSettings(path, QSettings.Format.IniFormat)
    try:
        return float(settings.value("KDE/AnimationDurationFactor", 1)) == 0
    except (ValueError, TypeError):
        return False


class RubberButton(QGraphicsEffect):
    def __init__(self, control):
        super().__init__(control)
        self.depth = 0.0
        self.motion = QVariantAnimation(self)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.setDuration(150)
        self.motion.valueChanged.connect(self.set_depth)
        control.pressed.connect(self.press)
        control.released.connect(self.release)

    def set_depth(self, value):
        self.depth = float(value)
        self.update()

    def press(self):
        self.animate(1.0)

    def release(self):
        self.animate(0.0)

    def animate(self, target):
        control = self.parent()
        style = control.style()
        self.motion.stop()
        if (
            kde_reduced_motion()
            or not style.styleHint(QStyle.StyleHint.SH_Widget_Animate, None, control)
            or style.styleHint(
                QStyle.StyleHint.SH_Widget_Animation_Duration, None, control
            )
            <= 0
        ):
            self.set_depth(target)
            return
        self.motion.setStartValue(self.depth)
        self.motion.setEndValue(target)
        self.motion.start()

    def boundingRectFor(self, rect):
        return rect.adjusted(-9, -9, 9, 9)

    def draw(self, painter):
        control = self.parent()
        rect = self.sourceBoundingRect().adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        down = max(self.depth, float(control.isChecked())) if control.isEnabled() else 0
        height = (1 - down) if control.isEnabled() else 0.24
        rect.adjust(down, 1.5 * down, -down, 0)
        relief(painter, rect, radius, height)
        face = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        face.setColorAt(0, QColor("#f5f5f5" if control.underMouse() else "#f1f1f1"))
        face.setColorAt(0.5, QColor("#eaeaea"))
        face.setColorAt(1, QColor("#dcdcdf"))
        shape = rounded(rect, radius)
        painter.fillPath(shape, QColor("#e8e8e8"))
        painter.setOpacity(height)
        painter.fillPath(shape, face)
        painter.setPen(QPen(QColor("#99ffffff"), 1))
        painter.drawPath(shape)
        painter.setOpacity(1)
        relief(painter, rect, radius, down, True)
        painter.save()
        painter.translate(0, down)
        self.drawSource(painter)
        painter.restore()
        if control.hasFocus():
            painter.setPen(QPen(QColor("#7b68ee"), 2.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(rounded(rect.adjusted(1.5, 1.5, -1.5, -1.5), radius - 1.5))
        painter.restore()


def finish(root):
    for kind in (
        QPushButton,
        QListWidget,
        QPlainTextEdit,
        QLineEdit,
        QSpinBox,
        QComboBox,
    ):
        for widget in root.findChildren(kind):
            if isinstance(widget, QLineEdit) and isinstance(
                widget.parent(), (QComboBox, QSpinBox)
            ):
                continue
            if kind is QPushButton:
                if not widget.graphicsEffect():
                    widget.setGraphicsEffect(RubberButton(widget))
            elif not widget.findChild(Recess):
                Recess(widget)
