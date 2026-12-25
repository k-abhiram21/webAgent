"""User-local Linux launchers and reversible, opt-in relay registration."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from . import bridge, doctor, registration

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"
STATE = ROOT / ".webagent-install.json"
BIN = Path.home() / ".local/bin"
DATA = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
CONFIG = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
OWNER = ENV / ".webagent-owned"


def desktop(relay, legacy=False):
    name = "WebAgent Relay" if relay else "WebAgent"
    command = ENV / "bin" / ("webagent-relay" if relay else "webagent")
    comment = (
        "Exchange web chat prompts and replies with DocParse"
        if relay
        else "Combine a prompt and full document text for manual pasting"
    )
    icon = "chat-message-new" if relay else "accessories-text-editor"
    exe = str(command)
    if not legacy:
        # Exec is parsed twice, first as a desktop string and then as argv.
        quoted = "".join(("\\" if c in '"`$\\' else "") + c for c in exe)
        exe = '"' + quoted.replace("\\", "\\\\").replace("%", "%%") + '"'
        icon = str(ROOT / "docparse/webagent.svg").replace("\\", "\\\\")
    args = "" if relay else " --gui %F"
    categories = "Office;Utility;" if legacy else "Utility;"
    return (
        f"[Desktop Entry]\nName={name}\nComment={comment}\nExec={exe}{args}\n"
        f"Icon={icon}\nTerminal=false\nType=Application\nCategories={categories}\n"
    )


def targets(full):
    files = {BIN / name: ENV / "bin" / name for name in ("webagent", "docparse")}
    files[DATA / "applications/webagent-docparse.desktop"] = desktop(False)
    if full:
        for name in ("webagent-code", "webagent-relay"):
            files[BIN / name] = ENV / "bin" / name
        files[DATA / "applications/webagent-relay.desktop"] = desktop(True)
    return files


def matches(path, content):
    if isinstance(content, Path):
        return path.is_symlink() and path.readlink() == content
    return not path.is_symlink() and path.is_file() and path.read_text() == content


def replace_text(path, text):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as output:
        output.write(text)
    os.replace(output.name, path)


def check_files(files, state, removing):
    for path, content in files.items():
        if not os.path.lexists(path) or matches(path, content):
            continue
        if path.suffix == ".desktop" and matches(
            path, desktop(path.stem == "webagent-relay", True)
        ):
            if not removing and path.name not in state["created"] + state["legacy"]:
                state["legacy"].append(path.name)
            continue
        raise ValueError(f"Refusing to change an unrelated or edited file at {path}")


def refresh():
    tool = shutil.which("update-desktop-database")
    if tool:
        subprocess.run([tool, str(DATA / "applications")], check=False)


def manage(mode, new):
    if not all(p.is_absolute() for p in (BIN, DATA, CONFIG)) or any(
        c in str(ROOT) for c in "\n\r\t"
    ):
        raise ValueError(
            "Use absolute desktop paths and a checkout without control characters."
        )
    identity = [str(p) for p in (ROOT, BIN, DATA, CONFIG)]
    state = {
        "identity": identity,
        "created": [],
        "legacy": [],
        "full": False,
        "plugin": False,
        "host": False,
    }
    if STATE.is_symlink():
        raise ValueError(f"Refusing linked setup record at {STATE}")
    if STATE.exists():
        state = json.loads(STATE.read_text())
        if state["identity"] != identity:
            raise ValueError(
                "Run setup from the original checkout and user environment."
            )
    if mode == "remove-relay":
        from .integration import configure

        configure("remove")
        if STATE.exists():
            state["plugin"] = state["host"] = False
            replace_text(STATE, json.dumps(state))
        print(
            "Registrations removed. Remove the unpacked extension in Brave and restart OpenCode when idle."
        )
        return

    if new:
        with OWNER.open("x") as marker:
            marker.write(json.dumps(identity))
    removing = mode == "uninstall"
    state["full"] |= mode == "relay"
    files = targets(state["full"])
    check_files(files, state, removing)
    if mode == "relay" or state["plugin"]:
        plugin = registration.register("status") == "Installed"
    if mode == "relay" or state["host"]:
        host = bridge.install("status")

    if removing:
        if state["plugin"]:
            registration.register("remove")
        if state["host"]:
            bridge.install("remove")
        for path in files:
            if path.name in state["created"]:
                path.unlink(missing_ok=True)
            elif path.name in state["legacy"] and path.exists():
                replace_text(path, desktop(path.stem == "webagent-relay", True))
        if matches(OWNER, json.dumps(identity)):
            shutil.rmtree(ENV)
        else:
            print("Kept the existing virtual environment.")
        STATE.unlink()
        print(
            "WebAgent removed. Checkout, documents, caches and OpenCode history kept."
        )
        if state["full"]:
            print(
                "Remove WebAgent in brave://extensions and restart OpenCode when idle."
            )
        refresh()
        return

    with ExitStack() as rollback:
        for path, content in files.items():
            if matches(path, content):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                rollback.callback(replace_text, path, path.read_text())
                replace_text(path, content)
            else:
                if isinstance(content, Path):
                    path.symlink_to(content)
                else:
                    with path.open("x") as out:
                        out.write(content)
                rollback.callback(path.unlink, missing_ok=True)
                if (
                    path.name not in state["created"]
                    and path.name not in state["legacy"]
                ):
                    state["created"].append(path.name)
        if mode == "relay":
            if not plugin:
                registration.register("install")
                state["plugin"] = True
                rollback.callback(registration.register, "remove")
            if not host:
                bridge.install()
                state["host"] = True
                rollback.callback(bridge.install, "remove")
        replace_text(STATE, json.dumps(state))
        rollback.pop_all()
    refresh()
    doctor.doctor()
    print("\nOpen WebAgent from your application menu.")
    if shutil.which("webagent") == str(BIN / "webagent"):
        print("Or run webagent from any directory.")
    else:
        print(
            "To enable the terminal command, add this to your shell profile and reopen the terminal:"
        )
        print('  export PATH="$HOME/.local/bin:$PATH"')
        print(f"Until then, run {BIN / 'webagent'}")
    if mode == "relay":
        if not any(
            shutil.which(name)
            for name in ("brave", "brave-browser", "brave-browser-stable")
        ):
            print(
                "Brave not found on PATH. Install desktop Brave to use the extension."
            )
        print(
            f"Open brave://extensions, enable Developer mode and load unpacked from {ROOT / 'browser'}."
        )
        print(
            "Restart OpenCode when idle. In a trusted project choose Build, then /models and Manual Relay."
        )


if __name__ == "__main__":
    mode = sys.argv[1]
    new = sys.argv[2:] == ["new"]
    try:
        if mode in ("documents", "relay"):
            from PySide6.QtWidgets import QApplication  # noqa: F401

            from . import core, gui  # noqa: F401
        manage(mode, new)
    except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
        raise SystemExit(f"Setup failed. {error}") from error
