"""A manual copy queue. The original preview stays frozen while this is open."""

from .soft_ui import finish, STYLE
from PySide6.QtCore import QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .chunks import DEFAULT_LIMIT, MINIMUM, split_message, units


class PartsDialog(QDialog):
    def __init__(self, parent, text):
        super().__init__(parent)
        self.text = text
        self.setWindowTitle("WebAgent · Copy in parts")
        self.resize(710, 590)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        def row(*items):
            line = QHBoxLayout()
            for w in items:
                if w is None:
                    line.addStretch()
                else:
                    line.addWidget(w)
            layout.addLayout(line)

        title = QLabel("Copy in parts")
        title.setObjectName("brand")
        layout.addWidget(title)
        hint = QLabel(
            "Paste and send each part in the same chat before copying the next. The last part asks for the answer. Splitting does not increase the chat’s context window."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.profile = QComboBox()
        self.profile.addItems(["ChatGPT · 9,800", "Custom"])
        self.size = QSpinBox()
        self.size.setRange(MINIMUM, 100000)
        self.size.setValue(DEFAULT_LIMIT)
        self.size.setKeyboardTracking(False)
        self.size.setSingleStep(100)
        self.size.setToolTip(
            "Maximum UTF-16 units per paste, including part labels and instructions"
        )
        self.reset = QPushButton("Start over")
        row(self.profile, QLabel("Max characters"), self.size, None, self.reset)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        layout.addWidget(self.bar)
        self.label = QLabel()
        self.length = QLabel()
        row(self.label, None, self.length)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        layout.addWidget(self.view, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("notice")
        layout.addWidget(self.status)
        self.jump = QSpinBox()
        self.jump.setKeyboardTracking(False)
        self.again = QPushButton("Re-copy last")
        self.next = QPushButton("Copy next")
        self.next.setObjectName("main")
        for b in (self.again, self.next, self.reset):
            b.setAutoDefault(False)
        row(QLabel("Go to"), self.jump, None, self.again, self.next)
        self.again.clicked.connect(self.recopy)
        self.next.clicked.connect(self.advance)
        self.reset.clicked.connect(self.restart)
        self.profile.activated.connect(self.preset)
        self.size.valueChanged.connect(self.rebuild)
        self.jump.valueChanged.connect(self.seek)
        QShortcut("Ctrl+Return", self, activated=self.next.click)
        QShortcut("Ctrl+Enter", self, activated=self.next.click)
        self.next.setToolTip("Copy the previewed part and advance (Ctrl+Enter)")
        self.bridge = None
        self.share = QPushButton("Share with Brave")
        self.share.setCheckable(True)
        self.share.toggled.connect(self.sharing)
        self.finished.connect(lambda: self.share.setChecked(False))
        self.connection = QLabel("Keep this window open while sharing.")
        self.presence = QTimer(self)
        self.presence.timeout.connect(self.browser_state)
        row(self.share, self.connection)
        if not self.parent():
            self.setStyleSheet(STYLE)
        finish(self)
        self.rebuild()

    def sharing(self, enabled):
        from .bridge import Queue

        if enabled:
            try:
                self.bridge = Queue(self.parts)
            except OSError as exc:
                self.share.setChecked(False)
                self.status.setText(
                    f"Cannot share. Check for another active queue. {exc}"
                )
                return
        elif self.bridge:
            self.bridge.close()
            self.bridge = None
        self.share.setText("Stop sharing" if enabled else "Share with Brave")
        self.size.setEnabled(not enabled)
        self.profile.setEnabled(not enabled)
        self.status.setText(
            "Open the WebAgent extension in Brave. Browser progress is independent."
            if enabled
            else "Sharing stopped."
        )

        if enabled:
            self.presence.start(900)
        else:
            self.presence.stop()
        self.browser_state()

    def browser_state(self):
        if self.bridge:
            self.connection.setText(
                "●  Brave connected"
                if self.bridge.connected()
                else "Sharing on · Waiting for Brave"
            )
        else:
            self.connection.setText("Keep this window open while sharing.")

    def preset(self, index):
        if index == 0:
            self.size.setValue(DEFAULT_LIMIT)
        else:
            self.size.setFocus()
            self.size.selectAll()

    def rebuild(self):
        changed = getattr(self, "last", None) is not None
        limit = self.size.value()
        self.profile.setCurrentIndex(int(limit != DEFAULT_LIMIT))
        self.parts = split_message(self.text, limit)
        self.jump.blockSignals(True)
        self.jump.setRange(1, len(self.parts))
        self.jump.blockSignals(False)
        self.bar.setRange(0, len(self.parts))
        self.restart()
        if changed:
            self.status.setText(
                "Size changed. Start from part 1 in a fresh chat to avoid gaps or repeats."
            )

    def restart(self):
        self.last = None
        self.seek(1)
        self.status.setText(
            "Ready. Ctrl+Enter copies the part shown."
            if len(self.parts) > 1
            else "Fits in one paste. No part labels added."
        )

    def seek(self, number):
        self.index = number - 1
        self.display()
        self.status.setText(
            f"Ready to copy part {number}. Check the order before continuing."
        )

    def display(self):
        total = len(self.parts)
        done = self.index == total
        number = min(total, self.index + 1)
        part = self.parts[number - 1]
        self.view.setPlainText(part)
        self.label.setText(
            ("Last copied" if done else "Next to copy") + f"   ·   {number} of {total}"
        )
        self.length.setText(f"{units(part):,} / {self.size.value():,} characters")
        self.bar.setValue(self.index)
        self.jump.blockSignals(True)
        self.jump.setValue(number)
        self.jump.blockSignals(False)
        self.again.setEnabled(self.last is not None)
        self.next.setEnabled(not done)
        self.next.setText("Finished" if done else f"Copy next  ·  {number}/{total}")

    def advance(self):
        if self.index >= len(self.parts):
            return
        QApplication.clipboard().setText(self.parts[self.index])
        self.last = self.index
        self.index += 1
        self.display()
        self.status.setText(
            f"Copied part {self.index}. Paste and send it now."
            if self.index < len(self.parts)
            else "Final part copied. Paste and send it to finish."
        )

    def recopy(self):
        if self.last is None:
            return
        QApplication.clipboard().setText(self.parts[self.last])
        self.status.setText(f"Copied part {self.last + 1} again. Next part unchanged.")
