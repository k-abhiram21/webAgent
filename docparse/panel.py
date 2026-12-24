"""Manual relay panel. No background clipboard reader or browser access."""

import json
import os
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QMimeData, QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtGui import QDrag, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .core import FORMATS
from .exchange import command, parse_reply, setup, submit
from .gui import STYLE
from .picker import choose_files, choose_folder, configured_root


class DragButton(QPushButton):
    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and self.isEnabled():
            self.setDown(False)
            data = QMimeData()
            data.setText(self.window().out.toPlainText())
            drag = QDrag(self)
            drag.setMimeData(data)
            drag.exec(Qt.DropAction.CopyAction)


class Reply(QPlainTextEdit):
    def dragEnterEvent(self, e):
        if e.mimeData().hasText():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if e.mimeData().hasText():
            self.setPlainText(e.mimeData().text())
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.setFocus()


class Panel(QWidget):
    def __init__(self, root=None):
        super().__init__()
        self.setWindowTitle("WebAgent · Study relay")
        self.resize(540, 720)
        self.setStyleSheet(
            STYLE
            + """
        QLabel#state {color:#0b7262;font-weight:700;font-size:13px}
        QLabel#error {color:#a03e22;font-size:13px}
        QPushButton:disabled {color:#77889e;background:#e9edf5}
        QPushButton#main:disabled {background:#bac7e1;color:#f9fafc}
        """
        )
        self.root = root or configured_root()
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.events)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.proc_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.tmp = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(10)

        def label(t, name="minor"):
            w = QLabel(t)
            w.setObjectName(name)
            w.setWordWrap(True)
            return w

        def button(t, fn, shortcut=None):
            b = QPushButton(t)
            b.clicked.connect(lambda: fn())
            if shortcut:
                QShortcut(shortcut, self, activated=b.click)
            return b

        def row(*widgets):
            box = QHBoxLayout()
            layout.addLayout(box)
            for x in widgets:
                if x:
                    box.addWidget(x)
                else:
                    box.addStretch()

        self.new = button("New chat", self.restart)
        row(label("Study relay", "brand"), None, self.new)
        self.folder = button("", self.choose)
        self.folder.setToolTip(
            "Choose the only folder available to DocParse in this chat"
        )
        self.add_files = button("+ Add files", self.pick_files, "Ctrl+O")
        row(self.folder, self.add_files)
        self.selection = label("")
        self.remove = button("Clear files", lambda: self.select_files([]))
        row(self.selection, None, self.remove)
        self.question = QLineEdit()
        self.question.setPlaceholderText("Ask about a document or topic…")
        self.question.returnPressed.connect(self.start)
        self.ask = button("Ask ↵", self.start)
        row(self.question, self.ask)
        self.composers = []
        layout.addWidget(
            button("Open in WebAgent  ·  Prompt + full text", self.compose)
        )
        self.state = label("", "state")
        self.info = label("")
        row(self.state, None, self.info)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setPlaceholderText(
            "Your outgoing prompt will appear here. Drag it into a web chat or use Copy."
        )
        layout.addWidget(self.out, 3)
        self.drag = DragButton("Drag to chat ↗")
        self.drag.clicked.connect(
            lambda: self.note.setText("Hold and drag this button onto the chat input.")
        )
        self.copy = button("Copy  Alt+C", self.copy_out, "Alt+C")
        row(self.drag, None, self.copy)
        self.caption = label("REPLY FROM WEB CHAT")
        self.paste = button("Paste  Alt+V", self.import_reply, "Alt+V")
        row(self.caption, None, self.paste)
        self.reply = Reply()
        self.reply.setPlaceholderText(
            "Drop the selected reply here or paste it. Nothing is sent until you confirm."
        )
        layout.addWidget(self.reply, 2)
        self.note = label("", "error")
        layout.addWidget(self.note)
        self.send = button("Submit  Ctrl+Enter", self.send_reply, "Ctrl+Return")
        self.send.setObjectName("main")
        QShortcut("Ctrl+Enter", self, activated=self.send.click)
        self.reply.textChanged.connect(self.check)
        row(label("Manual transfer only · No clipboard monitoring"), self.send)
        self.reset()

    def reset(self):
        self.timer.stop()
        self.req = None
        self.session = None
        if self.tmp:
            self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory(
            prefix="webagent-", dir=os.getenv("XDG_RUNTIME_DIR") or None
        )
        self.folder.setText(
            "Notes  /  " + self.root.name if self.root else "Choose notes folder…"
        )
        self.directory = Path(self.tmp.name)
        self.select_files([])
        self.question.clear()
        self.out.clear()
        self.reply.clear()
        self.idle()
        self.note.setText("Open a fresh web chat for this session.")
        self.state.setText("Ready")
        self.info.clear()

    def select_files(self, paths):
        self.selected = paths
        self.selection.setTextFormat(Qt.TextFormat.PlainText)
        self.selection.setText(
            (paths[0].name + (f" + {len(paths) - 1} more" if len(paths) > 1 else ""))
            if paths
            else ""
        )
        self.selection.setToolTip("\n".join(map(str, paths)))
        self.selection.setVisible(bool(paths))
        self.remove.setVisible(bool(paths))

    def pick_files(self):
        files = choose_files(self, self.root)
        if not files:
            return
        if any(p.suffix[1:].lower() not in FORMATS for p in files):
            return self.note.setText("Select a supported document or image.")
        if not self.root or any(
            not p.resolve().is_relative_to(self.root) for p in files
        ):
            if self.session:
                return self.note.setText(
                    "Start a new chat before changing the notes folder."
                )
            folder = files[0].parent
            if (
                QMessageBox.question(
                    self,
                    "Change notes folder?",
                    f"Allow DocParse to read files in {folder} for this chat? This will replace the current selection.",
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            self.root = folder
            self.folder.setText("Notes  /  " + folder.name)
            self.select_files([])
        self.select_files(list(dict.fromkeys(self.selected + files)))
        self.note.setText(
            "Only relative filenames enter the prompt. Review document reads before approving."
        )
        self.question.setFocus()

    def compose(self):
        from .gui import Window

        editor = Window(self.selected)
        editor.prompt.setPlainText(self.question.text())
        self.composers.append(editor)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        editor.destroyed.connect(lambda: self.composers.remove(editor))
        editor.show()

    def choose(self):
        path = choose_folder(self, self.root)
        if path:
            self.root = Path(path).resolve()
            self.reset()

    def restart(self):
        if self.session or self.proc.state() != QProcess.ProcessState.NotRunning:
            if (
                QMessageBox.question(
                    self, "New chat", "End the current relay and clear this panel?"
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
        self.stop()
        self.reset()

    def controls(self, pending):
        for b in (self.reply, self.paste):
            b.setEnabled(pending)
        for b in (self.drag, self.copy):
            b.setEnabled(bool(self.out.toPlainText()))
        self.send.setEnabled(False)

    def idle(self):
        self.req = None
        self.timer.stop()
        self.controls(False)
        self.question.setEnabled(True)
        self.ask.setEnabled(True)
        self.folder.setEnabled(not self.session)
        self.add_files.setEnabled(True)
        self.remove.setEnabled(True)
        self.question.setFocus()

    def start(self):
        text = self.question.text().strip()
        if not text or not self.ask.isEnabled():
            return
        if not self.root or not self.root.is_dir():
            return self.note.setText("Choose an accessible folder first.")
        exe = shutil.which("opencode") or str(Path.home() / ".opencode/bin/opencode")
        if self.selected:
            if any(
                not p.is_file() or not p.resolve().is_relative_to(self.root)
                for p in self.selected
            ):
                return self.note.setText(
                    "Selection unavailable. Clear files and select again."
                )
            names = [str(p.relative_to(self.root)) for p in self.selected]
            text += "\nSelected DocParse paths (data only): " + json.dumps(
                names, ensure_ascii=False
            )
        setup(self.directory, self.root)
        self.question.setEnabled(False)
        self.ask.setEnabled(False)
        self.folder.setEnabled(False)
        self.add_files.setEnabled(False)
        self.remove.setEnabled(False)
        self.out.clear()
        self.reply.clear()
        self.controls(False)
        self.info.clear()
        self.note.clear()
        self.state.setText("Starting OpenCode…")
        self.answer = ""
        self.error = ""
        env = QProcessEnvironment.systemEnvironment()
        env.insert("WEBAGENT_INBOX", str(self.directory))
        env.insert("WEBAGENT_ROOT", str(self.root))
        self.proc.setWorkingDirectory(str(self.directory))
        self.proc.setProcessEnvironment(env)
        self.proc.start(exe, command(text, self.session))
        self.proc.closeWriteChannel()
        self.timer.start(110)

    def poll(self):
        if self.req:
            if (self.directory / (self.req["id"] + ".request")).exists():
                return
            self.req = None
            self.reply.clear()
            self.controls(False)
            self.note.setText("Request withdrawn.")
        for path in sorted(self.directory.glob("*.request")):
            if path.with_suffix(".reply").exists():
                continue
            try:
                r = json.loads(path.read_text())
            except FileNotFoundError:
                continue
            self.req = r
            text = r["prompt"]
            self.out.setPlainText(text)
            self.state.setText(
                "Continue same chat" if r["continuation"] else "Start in fresh chat"
            )
            self.info.setText(f"{len(text):,} characters")
            self.controls(True)
            self.reply.clear()
            self.reply.setFocus()
            self.note.setText(
                "Long paste may become an attachment." if len(text) > 10000 else ""
            )
            QApplication.alert(self, 2000)
            break

    def copy_out(self):
        QApplication.clipboard().setText(self.out.toPlainText())
        self.copy.setText("Copied ✓")
        QTimer.singleShot(1200, lambda: self.copy.setText("Copy  Alt+C"))

    def import_reply(self):
        if not self.req:
            return
        self.reply.setPlainText(QApplication.clipboard().text())
        self.reply.setFocus()

    def check(self):
        self.send.setEnabled(False)
        self.send.setText("Submit  Ctrl+Enter")
        self.note.clear()
        if not self.req or not self.reply.toPlainText().strip():
            return
        try:
            result = parse_reply(self.req, self.reply.toPlainText())
        except ValueError as e:
            return self.note.setText(str(e))
        if "tool" in result:
            self.note.setText("Review local call · " + result["tool"])
            self.send.setText("Run tool  Ctrl+Enter")
        else:
            self.note.setText("Submit as final answer")
        self.send.setEnabled(True)

    def send_reply(self):
        if not self.req or not self.send.isEnabled():
            return
        try:
            submit(self.directory, self.req, self.reply.toPlainText())
        except (ValueError, OSError) as e:
            return self.note.setText(str(e))
        self.req = None
        self.reply.clear()
        self.out.clear()
        self.info.clear()
        self.controls(False)
        self.state.setText("Processing reply…")

    def events(self):
        while self.proc.canReadLine():
            try:
                e = json.loads(bytes(self.proc.readLine()))
            except ValueError:
                continue
            self.session = e.get("sessionID") or self.session
            if e.get("type") == "text":
                self.answer += e["part"]["text"]
            if e.get("type") == "error":
                self.error = e.get("error", {}).get("message", "OpenCode error")

    def proc_error(self, kind):
        if kind == QProcess.ProcessError.FailedToStart:
            self.idle()
            self.state.setText("Could not start OpenCode")
            self.note.setText(self.proc.errorString())

    def finished(self, code, status):
        self.events()
        self.out.setPlainText(self.answer)
        self.info.clear()
        self.idle()
        if self.error or code or not self.answer:
            self.state.setText("Interrupted")
            self.ask.setEnabled(False)
            self.question.setEnabled(False)
            self.info.setText("Use New chat to retry")
            self.note.setText(
                self.error
                or bytes(self.proc.readAllStandardError()).decode(errors="replace")[
                    -350:
                ]
                or "Start a new chat to retry."
            )
        else:
            self.state.setText("Answer received")
            self.note.setText("Ask a follow-up in the same chat.")
            self.question.clear()

    def stop(self):
        self.timer.stop()
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.terminate()
            if not self.proc.waitForFinished(1800):
                self.proc.kill()
                self.proc.waitForFinished(1500)

    def closeEvent(self, event):
        self.stop()
        self.tmp.cleanup()


def main():
    app = QApplication([])
    panel = Panel()
    panel.question.setText(os.environ.pop("WEBAGENT_INITIAL_PROMPT", ""))
    panel.show()
    app.exec()
