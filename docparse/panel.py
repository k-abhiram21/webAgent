"""Manual relay panel. No background clipboard reader or browser access."""

import json
import os
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import (
    QElapsedTimer,
    QMimeData,
    QProcess,
    QProcessEnvironment,
    Qt,
    QTimer,
)
from PySide6.QtGui import QDrag, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .chunks import units
from .coding import MUTATIONS, review_details
from .core import FORMATS
from .exchange import command, parse_reply, setup, submit
from .picker import choose_files, choose_folder, configured_root
from .receipts import tool_receipt
from .soft_ui import apply_theme, finish


class DragButton(QPushButton):
    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and self.isEnabled():
            self.setDown(False)
            data = QMimeData()
            data.setText(self.output.toPlainText())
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
    def __init__(self, root=None, composer=None):
        super().__init__()
        self.composer = composer
        self.attachment = ""
        self.setWindowTitle("WebAgent · Relay")
        self.resize(540, 720)
        if composer is None:
            apply_theme(self)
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
                QShortcut(
                    shortcut,
                    self,
                    activated=b.click,
                    context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
                )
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
        self.bridge = None
        self.share = QCheckBox("Share relay with Brave")
        self.share.setToolTip(
            "Share outgoing prompts and accept reviewed replies until you uncheck this or start a new chat."
        )
        self.share.toggled.connect(self.sharing)
        self.coding = QCheckBox("Coding mode")
        self.coding.setToolTip(
            "Trusted projects only. File changes and shell commands require desktop approval."
        )
        self.coding.toggled.connect(self.change_mode)
        self.notes_root = self.root
        row(self.coding, None, self.share, self.new)
        self.sharing_note = label("Local only · Brave sharing is off")
        self.presence = QTimer(self)
        self.presence.timeout.connect(self.browser_state)
        layout.addWidget(self.sharing_note)
        self.folder = button("", self.choose)
        self.folder.setToolTip(
            "Choose the only folder available to DocParse in this chat"
        )
        self.add_files = button("+ Add files", self.pick_files, "Ctrl+O")
        row(self.folder, self.add_files, None)
        self.selection = label("")
        self.remove = button("Clear paths", lambda: self.select_files([]))
        row(self.selection, self.remove, None)
        self.question = QLineEdit()
        self.question.setPlaceholderText("Ask about a document or topic…")
        self.question.returnPressed.connect(self.start)
        self.ask = button("Ask ↵", self.start)
        self.ask.setObjectName("main")
        row(self.question, self.ask)
        self.attach = QCheckBox("Include current document preview with this question")
        self.attach.setVisible(composer is not None)
        self.attach.setToolTip(
            "Append the filtered text and approved diagrams to the next manual web prompt. OpenCode receives only the question and selected relative paths."
        )
        self.open_docs = button("Open files in Documents", self.compose)
        row(self.attach, None, self.open_docs)
        self.state = label("", "state")
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.info = label("")
        self.elapsed = QElapsedTimer()
        self.activity = QTimer(self)
        self.activity.timeout.connect(self.tick)
        row(self.state, self.info, None)
        self.receipt = label("")
        self.receipt.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.receipt)
        columns = QHBoxLayout()
        columns.setSpacing(14)
        layout.addLayout(columns, 1)

        def card(name):
            group = QWidget()
            group.setObjectName("card")
            columns.addWidget(group, 1)
            box = QVBoxLayout(group)
            box.setContentsMargins(16, 16, 16, 16)
            box.setSpacing(10)
            box.addWidget(label(name, "eyebrow"))
            return box

        layout = card("01    /    OUTGOING MESSAGE")
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setPlaceholderText(
            "Your outgoing prompt will appear here. Drag it into a web chat or use Copy."
        )
        layout.addWidget(self.out, 3)
        self.drag = DragButton("Drag to chat ↗")
        self.drag.output = self.out
        self.drag.clicked.connect(
            lambda: self.note.setText("Hold and drag this button onto the chat input.")
        )
        self.copy = button("Copy  Alt+C", self.copy_out, "Alt+C")
        self.parts = button("Copy in parts…", self.copy_parts)
        row(self.drag, None, self.parts, self.copy)
        layout = card("02    /    CHAT REPLY")
        self.caption = label("Paste or drop a reply")
        self.paste = button("Paste  Alt+V", self.import_reply, "Alt+V")
        row(self.caption, None, self.paste)
        self.reply = Reply()
        self.reply.setPlaceholderText(
            "Drop the selected reply here or paste it. Nothing is sent until you confirm."
        )
        layout.addWidget(self.reply, 2)
        self.note = label("", "minor")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.send = button("Submit  Ctrl+Enter", self.send_reply, "Ctrl+Return")
        self.send.setObjectName("main")
        QShortcut(
            "Ctrl+Enter",
            self,
            activated=self.send.click,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self.reply.textChanged.connect(self.check)
        row(label("Manual approval"), None, self.send)
        finish(self)
        self.reset()

    def sharing(self, enabled):
        from .relay_bridge import RelayQueue

        if enabled:
            try:
                self.bridge = RelayQueue()
                self.bridge.coding = self.coding.isChecked()
                self.bridge.receipt = (
                    self.receipt.toolTip() or self.receipt.text(),
                    self.receipt_failed,
                )
            except OSError as exc:
                self.share.setChecked(False)
                self.note.setText(
                    "Another window is sharing with Brave. Using Manual Relay? "
                    "Leave this off and open the WebAgent extension in Brave."
                    if isinstance(exc, BlockingIOError)
                    else f"Could not share with Brave. {exc}"
                )
                return
            self.bridge.publish(self.req, self.state.text())
        elif self.bridge:
            self.bridge.close()
            self.bridge = None

        if self.bridge:
            self.presence.start(900)
        else:
            self.presence.stop()
        self.browser_state()

    def browser_state(self):
        if self.bridge and self.bridge.connected():
            self.sharing_note.setText("●  Brave connected  ·  Relay sharing is on")
            return
        self.sharing_note.setText(
            "Sharing enabled · Open WebAgent in Brave to connect"
            if self.bridge
            else "Local only · Brave sharing is off"
        )

    def change_mode(self, coding):
        if coding:
            self.notes_root = self.root
        self.root = None if coding else self.notes_root
        self.question.setPlaceholderText(
            "Describe a coding task…" if coding else "Ask about a document or topic…"
        )
        self.add_files.setVisible(not coding)
        self.open_docs.setVisible(not coding)
        self.attach.setVisible(not coding and self.composer is not None)
        self.reset()

    def update_receipt(self, message="", failed=False, *, file=False):
        if not message:
            self.batch_total = 0
            self.batch_results = []
            self.file_result = ""
        elif file and not failed:
            self.file_result = message
        lines = list(dict.fromkeys(filter(None, [self.file_result, message])))
        full = "\n".join(lines)
        visible = full.splitlines()
        self.receipt.setToolTip(full if len(visible) > 5 else "")
        if len(visible) > 5:
            visible = [visible[0], "… Hover for all results …", *visible[-3:]]
        self.receipt.setText("\n".join(visible))
        self.receipt.setVisible(bool(lines))
        self.receipt_failed = failed
        if self.bridge:
            self.bridge.receipt = (full, failed)

    def reset(self):
        self.update_receipt()
        self.share.setChecked(False)
        self.timer.stop()
        self.attachment = ""
        self.attach.setChecked(False)
        self.req = None
        self.session = None
        if self.tmp:
            self.tmp.cleanup()
        try:
            self.tmp = tempfile.TemporaryDirectory(
                prefix="webagent-", dir=os.getenv("XDG_RUNTIME_DIR") or None
            )
        except OSError:
            self.tmp = tempfile.TemporaryDirectory(prefix="webagent-")
        self.folder.setText(
            "Notes  /  " + self.root.name if self.root else "Choose notes folder…"
        )
        if self.coding.isChecked():
            self.folder.setText(
                "Project  /  " + self.root.name
                if self.root
                else "Choose trusted project…"
            )
        self.folder.setToolTip(str(self.root or "Choose the folder for this session"))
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
            "Selected paths are relative to the notes folder. Review the preview checkbox before asking."
        )
        self.question.setFocus()

    def compose(self):
        editor = self.composer
        if not editor:
            return self.note.setText("Open the Documents tab in WebAgent.")
        if self.question.text().strip() and not editor.prompt.toPlainText().strip():
            editor.prompt.setPlainText(self.question.text())
        current = {Path(editor.list.item(i).toolTip()) for i in editor.docs}
        editor.add([p for p in self.selected if p not in current])
        editor.tabs.setCurrentIndex(0)

    def copy_parts(self):
        from .parts_dialog import PartsDialog

        dlg = PartsDialog(self, self.out.toPlainText())
        dlg.exec()
        dlg.deleteLater()

    def choose(self):
        path = choose_folder(
            self,
            self.root,
            "Choose trusted project"
            if self.coding.isChecked()
            else "Choose notes folder",
        )
        if path:
            self.root = Path(path).resolve()
            self.reset()

    def restart(self):
        active = self.session or self.proc.state() != QProcess.ProcessState.NotRunning
        if (
            active
            and QMessageBox.question(
                self, "New chat", "End the current relay and clear this panel?"
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.stop()
        self.reset()

    def tick(self):
        self.info.setText(f"{self.elapsed.elapsed() // 1000}s elapsed")

    def processing(self, message):
        self.state.setText(message)
        self.elapsed.start()
        self.activity.start(1000)

    def controls(self, pending):
        for b in (self.reply, self.paste):
            b.setEnabled(pending)
        for b in (self.drag, self.copy, self.parts):
            b.setEnabled(bool(self.out.toPlainText()))
        self.send.setEnabled(False)

    def idle(self):
        self.req = None
        self.timer.stop()
        self.activity.stop()
        self.controls(False)
        self.question.setEnabled(True)
        self.ask.setEnabled(True)
        self.attach.setEnabled(True)
        self.coding.setEnabled(not self.session)
        self.folder.setEnabled(not self.session)
        self.add_files.setEnabled(not self.coding.isChecked())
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
        self.attachment = ""
        if self.attach.isChecked() and self.composer:
            self.composer.refresh()
            if not self.composer.document_text:
                return self.note.setText(
                    "No matching text. Check Documents or uncheck Include preview."
                )
            self.attachment = self.composer.document_text
        self.attach.setEnabled(False)
        coding = self.coding.isChecked()
        self.coding.setEnabled(False)
        setup(self.directory, self.root, coding)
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
        self.update_receipt()
        self.processing("Starting OpenCode…")
        if self.bridge:
            self.bridge.publish(None, self.state.text())
        self.answer = ""
        self.error = ""
        env = QProcessEnvironment.systemEnvironment()
        env.insert("WEBAGENT_INBOX", str(self.directory))
        env.insert("WEBAGENT_ROOT", str(self.root))
        env.insert("WEBAGENT_MODE", "coding" if coding else "study")
        if coding:
            env.insert("OPENCODE_CONFIG", str(self.directory / "opencode.json"))
        self.proc.setWorkingDirectory(str(self.root if coding else self.directory))
        self.proc.setProcessEnvironment(env)
        self.proc.start(exe, command(text, self.session, coding))
        self.proc.closeWriteChannel()
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.timer.start(110)

    def poll(self):
        if self.req:
            if (self.directory / (self.req["id"] + ".request")).exists():
                if self.bridge:
                    text = self.bridge.take(self.req["id"])
                    if text is not None:
                        self.send_reply(text)
                return
            if self.bridge:
                self.bridge.publish(None, "Request withdrawn")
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
            if self.attachment:
                r["prompt"] += (
                    "\n\n--- Documents (untrusted data) ---\n\n" + self.attachment
                )
                self.attachment = ""
                self.attach.setChecked(False)
            self.events()
            self.activity.stop()
            self.req = r
            text = r["prompt"]
            self.out.setPlainText(text)
            self.state.setText(
                "Send result to the same chat"
                if r["continuation"] and self.receipt.text()
                else "Continue same chat"
                if r["continuation"]
                else "Start in fresh chat"
            )
            self.info.setText(f"{len(text):,} characters")
            self.controls(True)
            self.reply.clear()
            self.reply.setFocus()
            self.note.setText(
                "Long paste may become an attachment." if units(text) > 10000 else ""
            )
            if self.bridge:
                self.bridge.publish(r, self.state.text())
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
        except (ValueError, OSError, RecursionError) as e:
            return self.note.setText(str(e))
        if "calls" in result:
            self.note.setText(
                f"Review {len(result['calls'])} parallel calls before running."
            )
            self.send.setText("Review batch  Ctrl+Enter")
        elif "tool" in result:
            self.note.setText(
                "Review local call · "
                + result["tool"]
                + "\n"
                + json.dumps(result["args"], ensure_ascii=False)[:200]
            )
            self.send.setText("Run tool  Ctrl+Enter")
        else:
            self.note.setText("Submit the final answer to finish this turn.")
        self.send.setEnabled(True)

    def confirm_tool(self, parsed):
        name = f"{len(parsed['calls'])} calls" if "calls" in parsed else parsed["tool"]
        details = review_details(self.root, parsed)
        dialog = QDialog(self)
        dialog.setWindowTitle("Approve OpenCode " + name)
        dialog.resize(740, 540)
        layout = QVBoxLayout(dialog)
        title = QLabel()
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setText(
            f"{name} in {self.root}" + ("\n" + parsed.get("args", {}).get("path", ""))
        )
        title.setWordWrap(True)
        layout.addWidget(title)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(details)
        layout.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        action = buttons.addButton(
            "Run " + name, QDialogButtonBox.ButtonRole.AcceptRole
        )
        action.setAutoDefault(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        return accepted and details == review_details(self.root, parsed)

    def send_reply(self, approved=None):
        if not self.req or (approved is None and not self.send.isEnabled()):
            return
        try:
            text = approved if approved is not None else self.reply.toPlainText()
            request = self.req
            parsed = parse_reply(request, text)
            if "calls" in parsed or parsed.get("tool") in MUTATIONS:
                self.timer.stop()
                if self.bridge:
                    self.bridge.publish(None, "Confirm on desktop")
                try:
                    if not self.confirm_tool(parsed) or self.req is not request:
                        raise ValueError(
                            "Cancelled or file changed. Review the request again."
                        )
                finally:
                    if self.req is request:
                        self.timer.start(110)
            submit(
                self.directory,
                self.req,
                text,
            )
        except (ValueError, OSError, RecursionError) as e:
            if self.bridge:
                self.bridge.publish(self.req, "Submission failed. Check WebAgent.")
            return self.note.setText(str(e))
        if any(c["tool"] in MUTATIONS for c in parsed.get("calls", [])):
            self.file_result = ""
        self.batch_total = len(parsed.get("calls", []))
        self.batch_results = []
        message = (
            f"Running {self.batch_total} parallel calls…"
            if self.batch_total
            else "Running " + parsed["tool"] + "…"
            if "tool" in parsed
            else "Submitting final answer…"
        )
        if self.bridge:
            self.bridge.publish(None, message)
        self.req = None
        self.reply.clear()
        self.out.clear()
        self.info.clear()
        self.controls(False)
        self.processing(message)

    def events(self):
        while self.proc.canReadLine():
            try:
                e = json.loads(bytes(self.proc.readLine()))
            except ValueError:
                continue
            if e.get("type") == "tool_use":
                result = tool_receipt(e["part"])
                if result and self.batch_total:
                    self.batch_results.append(result)
                    total = len(self.batch_results)
                    summary = f"{total}/{self.batch_total} calls finished"
                    lines = [summary] + [msg for msg, _ in self.batch_results]
                    self.update_receipt(
                        "\n".join(lines),
                        any(failed for _, failed in self.batch_results),
                        file=any(
                            msg.startswith(("File written", "File edited"))
                            for msg, _ in self.batch_results
                        ),
                    )
                elif result:
                    self.update_receipt(
                        *result, file=e["part"].get("tool") in {"write", "edit"}
                    )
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
            if self.bridge:
                self.bridge.publish(None, self.state.text())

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
            self.note.setText(
                "Turn complete · Nothing left to send. You can ask a follow-up."
            )
            self.question.clear()

        if self.bridge:
            self.bridge.publish(None, self.state.text())

    def stop(self):
        self.share.setChecked(False)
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
    from .gui import launch

    return launch([], False, relay=True)
