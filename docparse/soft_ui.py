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
    QApplication,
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

LIGHT = dict(
    canvas="#f7f7f7",
    paper="#ffffff",
    ink="#191919",
    text="#373737",
    quiet="#616161",
    edge="#dddddd",
    focus="#141414",
    selected="#eaeaea",
    accent="#222222",
    success="#303030",
    warn="#181818",
    on_action="#ffffff",
    hover="#f1f1f1",
    face=("#ffffff", "#f6f6f6", "#eaeaea"),
    primary=("#393939", "#242424", "#151515"),
    rim="#26000000",
    shadow="#313131",
    highlight="#ffffff",
)
DARK = dict(
    canvas="#121621",
    paper="#1b2233",
    ink="#f3f4ff",
    text="#d2d9eb",
    quiet="#a5afc7",
    edge="#344056",
    focus="#d0c5ff",
    selected="#343154",
    accent="#bdafff",
    success="#72e1ce",
    warn="#ffcb85",
    on_action="#211938",
    hover="#252c40",
    face=("#364159", "#2b3449", "#232b3f"),
    primary=("#d0c5ff", "#b5a3ff", "#a490ed"),
    rim="#35ffffff",
    shadow="#040710",
    highlight="#283246",
)


def theme():
    scheme = QApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Unknown:
        return (
            DARK if QApplication.palette().window().color().lightness() < 128 else LIGHT
        )
    return DARK if scheme == Qt.ColorScheme.Dark else LIGHT


def stylesheet(colors):
    return (
        """
QWidget {background:%(canvas)s;color:%(text)s;font:13px 'Noto Sans'}
QTabWidget::pane {border:0;border-top:1px solid %(edge)s}
QTabBar::tab {padding:13px 23px;color:%(quiet)s;font-weight:600;border-bottom:2px solid transparent}
QTabBar::tab:selected {color:%(accent)s;border-bottom-color:%(accent)s}
QTabBar::tab:hover:!selected {background:%(hover)s}
QTabBar::tab:selected:focus {background:%(selected)s}
QWidget#card {background:transparent;border:0}
QLabel,QCheckBox {background:transparent}
QLabel#brand {color:%(ink)s;font-size:19px;font-weight:bold;letter-spacing:-.5px}
QLabel#minor {color:%(quiet)s;font-size:12px}
QLabel#state,QLabel#notice {color:%(success)s;font-weight:600;padding:7px 0}
QLabel#warning {color:%(warn)s;padding:7px 0}
QLabel#eyebrow {color:%(accent)s;font-size:11px;letter-spacing:1px;font-weight:bold}
QListWidget,QPlainTextEdit,QLineEdit,QComboBox,QSpinBox,QPushButton {background:%(paper)s;border:1px solid %(edge)s;border-radius:9px;padding:7px;selection-background-color:%(selected)s;selection-color:%(ink)s}
QListWidget,QPlainTextEdit {padding:10px}
QComboBox::drop-down {width:20px;border:none}
QComboBox::down-arrow,QSpinBox::up-arrow,QSpinBox::down-arrow {image:none}
QSpinBox::up-button,QSpinBox::down-button {width:20px;border:none}
QPlainTextEdit,QLineEdit {placeholder-text-color:%(quiet)s}
QListWidget::item {padding:9px 4px;border-radius:5px}
QListWidget::item:selected {background:%(selected)s;color:%(accent)s;border-left:3px solid %(accent)s}
QPushButton {background:transparent;color:%(ink)s;border-color:transparent;font-weight:600;padding:8px 12px}
QPushButton:checked,QCheckBox:checked {color:%(success)s;font-weight:600}
QPushButton#main {color:%(on_action)s;font-size:14px;font-weight:bold}
QPushButton:disabled,QPushButton#main:disabled,QLineEdit:disabled {color:%(quiet)s}
QCheckBox::indicator {background:%(paper)s;border:1px solid %(quiet)s;border-radius:4px;width:14px;height:14px}
QCheckBox::indicator:checked {background:%(accent)s;border:3px solid %(edge)s;width:10px;height:10px}
QCheckBox::indicator:focus {border-color:%(focus)s}
QProgressBar {border:0;background:%(edge)s;border-radius:3px}
QProgressBar::chunk {background:%(accent)s;border-radius:3px}
QScrollBar:vertical {background:transparent;width:10px;margin:2px}
QScrollBar::handle:vertical {background:%(quiet)s;min-height:20px;border-radius:3px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:none}
"""
        % colors
    )


STYLE = stylesheet(LIGHT)


def apply_theme(window):
    window.setStyleSheet(stylesheet(theme()))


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
    colors = theme()
    for sign, color, opacity in (
        (-1, QColor(colors["highlight"]), 0.16),
        (1, QColor(colors["shadow"]), 0.18 if colors is DARK else 0.063),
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
        colors = theme()
        if isinstance(control, QComboBox):
            x, y = self.width() - 13, self.height() // 2
            painter.setPen(QPen(QColor(colors["quiet"]), 1.6))
            painter.drawLine(x - 4, y - 2, x, y + 2)
            painter.drawLine(x, y + 2, x + 4, y - 2)
        if isinstance(control, QSpinBox):
            x, y = self.width() - 12, self.height() // 2
            painter.setPen(QPen(QColor(colors["quiet"]), 1.5))
            for direction in (-1, 1):
                painter.drawLine(x - 3, y + direction * 4, x, y + direction * 7)
                painter.drawLine(x, y + direction * 7, x + 3, y + direction * 4)
        if control.hasFocus():
            painter.setPen(QPen(QColor(colors["focus"]), 2))
            painter.drawPath(rounded(rect.adjusted(1, 1, -1, -1), 8))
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
        colors = theme()
        primary = control.objectName() == "main"
        height = (1 - down) if control.isEnabled() else 0
        rect.adjust(down, 1.5 * down, -down, 0)
        relief(painter, rect, radius, height, spread=7)
        face = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        stops = colors["primary" if primary else "face"]
        for at, shade in zip((0, 0.55, 1), stops):
            color = QColor(shade)
            face.setColorAt(at, color.lighter(106) if control.underMouse() else color)
        shape = rounded(rect, radius)
        painter.fillPath(
            shape, QColor(stops[1] if control.isEnabled() else colors["canvas"])
        )
        painter.setOpacity(height)
        painter.fillPath(shape, face)
        painter.setOpacity(1)
        painter.setPen(
            QPen(QColor(colors["rim"] if control.isEnabled() else colors["edge"]), 1)
        )
        painter.drawPath(shape)
        relief(painter, rect, radius, down, True)
        painter.save()
        painter.translate(0, down)
        self.drawSource(painter)
        painter.restore()
        if control.hasFocus():
            painter.setPen(
                QPen(QColor(colors["on_action" if primary else "focus"]), 2.5)
            )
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
        QApplication,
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
