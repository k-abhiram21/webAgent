"""Inspect local installation files without starting the relay or reading chat content."""

import json
import os
import shutil
import sys
from importlib.util import find_spec
from pathlib import Path

from . import bridge, registration


def host_status(config):
    path = (
        config
        / "BraveSoftware/Brave-Browser/NativeMessagingHosts"
        / (bridge.NAME + ".json")
    )
    expected = Path(bridge.__file__).resolve()
    if not path.exists():
        return "Missing. From the checkout run python3 docparse/bridge.py --install"
    try:
        host = json.loads(path.read_text())
    except (ValueError, OSError):
        return f"Cannot read the registration. Inspect {path}"
    if not isinstance(host, dict) or any(
        host.get(key) != value
        for key, value in {
            "name": bridge.NAME,
            "type": "stdio",
            "allowed_origins": [bridge.ORIGIN],
            "path": str(expected),
        }.items()
    ):
        return f"Different registration. Check {path} before reinstalling."
    if not os.access(expected, os.X_OK):
        return f"Missing executable permission. Check {expected}"
    return "Registered for this checkout"


def relay_status():
    try:
        path = Path(bridge.endpoint())
    except (OSError, ValueError):
        return "Check XDG_RUNTIME_DIR. It must be private and owned by your user."
    if path.is_socket():
        return "Socket present. In Brave click Connect. Leave desktop sharing off if using OpenCode."
    return "Idle. Select Manual Relay in OpenCode and send a task to start sharing."


def doctor():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    print("WebAgent setup check\n")
    print("Documents")
    print(f"  Python {sys.version.split()[0]}")
    readers = {
        "pymupdf": "PDF",
        "PIL": "images",
        "docx": "Word",
        "pptx": "PowerPoint",
        "openpyxl": "Excel",
        "PySide6": "desktop",
    }
    missing = [name for module, name in readers.items() if find_spec(module) is None]
    if missing:
        print(
            "  Missing modules for "
            + ", ".join(missing)
            + ". Run uv sync --locked --python 3.12"
        )
    else:
        print("  Document reader and desktop modules found")
    for label, ready, help_text in [
        (
            "Image OCR",
            shutil.which("tesseract"),
            "Install Tesseract and English language data",
        ),
        (
            "PDF preview",
            os.access("/usr/bin/pdftoppm", os.X_OK),
            "Install Poppler utilities",
        ),
        (
            "CLI clipboard",
            shutil.which("wl-copy") or shutil.which("xclip"),
            "Install wl-clipboard or xclip",
        ),
    ]:
        print(f"  {label} · " + ("Executable found" if ready else help_text))

    print("\nCoding with OpenCode (optional)")
    exe = shutil.which("opencode") or Path.home() / ".opencode/bin/opencode"
    print(
        "  OpenCode · "
        + (
            "Executable found"
            if Path(exe).is_file() and os.access(exe, os.X_OK)
            else "Install OpenCode and add it to PATH"
        )
    )
    try:
        plugin = registration.register("status")
    except (ValueError, OSError):
        plugin = f"Different or unreadable files. Inspect {registration.plugin_path()}"
    if plugin == "Not installed":
        plugin += (
            ". Run .venv/bin/python -m docparse.registration install from the checkout"
        )
    print("  Manual Relay plugin · " + plugin)
    print("  Brave native host · " + host_status(config))
    folder = Path(__file__).resolve().parent.parent / "browser"
    try:
        version = json.loads((folder / "manifest.json").read_text())["version"]
        print(f"  Extension files · {version} at {folder}")
        print(
            "  Check brave://extensions for that version. Load unpacked or reload there."
        )
    except (OSError, ValueError, KeyError, TypeError):
        print(
            "  Extension files unavailable. Use the browser folder from the WebAgent checkout."
        )
    print("  Local connection · " + relay_status())
    print(
        "\nThis checks local files only. Confirm the selected model and browser connection in their windows."
    )
