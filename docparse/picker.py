"""KDE native dialogs for DocParse and Relay, with Qt fallback."""

import json
import os
import shutil
from pathlib import Path

from PySide6.QtCore import QEventLoop, QProcess, QProcessEnvironment
from PySide6.QtWidgets import QFileDialog

from .core import FORMATS, IMAGES

GROUPS = {
    "All supported files": FORMATS,
    "Documents": {"pdf", "doc", "docx", "pptx", "xlsx", "csv", "tsv"},
    "PDF": {"pdf"},
    "Word": {"doc", "docx"},
    "Images": IMAGES,
}
FILTERS = (
    ";;".join(
        label + " (" + " ".join("*." + ext for ext in sorted(group)) + ")"
        for label, group in GROUPS.items()
    )
    + ";;All files (*)"
)


def configured_root():
    config = (
        Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        / "opencode/opencode.json"
    )
    try:
        cmd = json.loads(config.read_text())["mcp"]["servers"]["docparse"]["command"]
        return Path(cmd[cmd.index("--root") + 1]).expanduser().resolve()
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def native(parent, args):
    """Return None only when KDE is unavailable. Cancel must not open a second picker."""
    exe = shutil.which("kdialog")
    if not exe or "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return None
    proc = QProcess()
    env = QProcessEnvironment.systemEnvironment()
    for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH"):
        env.remove(key)
    proc.setProcessEnvironment(env)
    loop = QEventLoop()
    proc.finished.connect(loop.quit)
    proc.start(exe, args)
    if not proc.waitForStarted(2000):
        return None
    parent.setEnabled(False)
    try:
        if proc.state() != QProcess.ProcessState.NotRunning:
            loop.exec()
    finally:
        parent.setEnabled(True)
    if proc.exitStatus() == QProcess.ExitStatus.CrashExit:
        return None
    if proc.exitCode() != 0:
        return []
    return bytes(proc.readAllStandardOutput()).decode().splitlines()


def choose_files(parent, root):
    folder = str(root if root and root.is_dir() else Path.home() / "Documents")
    paths = native(
        parent,
        [
            "--title",
            "Add files",
            "--multiple",
            "--separate-output",
            "--getopenfilename",
            folder,
            FILTERS,
        ],
    )
    if paths is None:
        paths = QFileDialog.getOpenFileNames(parent, "Add files", folder, FILTERS)[0]
    return [Path(p).resolve() for p in paths if p]


def choose_folder(parent, root):
    folder = str(root or Path.home())
    paths = native(
        parent, ["--title", "Choose notes folder", "--getexistingdirectory", folder]
    )
    if paths is None:
        return QFileDialog.getExistingDirectory(parent, "Choose notes folder", folder)
    return paths[0] if paths else ""
