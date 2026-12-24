"""Register a standalone OpenCode plugin without editing any settings files."""

import argparse
import json
import os
import sys
from pathlib import Path


def plugin_path():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "opencode/plugins/webagent-manual"


def source():
    module = Path(__file__).resolve().parent / "relay/manual.mjs"
    return (
        "// WebAgent Manual Relay. Managed by docparse.registration.\n"
        f"import {{ manualPlugin }} from {json.dumps(module.as_uri())};\n"
        f"export default manualPlugin({json.dumps(sys.executable)});\n"
    )


def register(action):
    path = plugin_path()
    relay = Path(__file__).resolve().parent / "relay"
    files = {
        "server.js": source(),
        "tui.js": (relay / "tui.mjs").read_text(),
        "selection.mjs": (relay / "selection.mjs").read_text(),
    }
    if path.is_symlink() or (
        path.exists()
        and (
            not path.is_dir()
            or {f.name for f in path.iterdir()} != set(files)
            or any(
                (path / name).is_symlink()
                or not (path / name).is_file()
                or (path / name).read_text() != content
                for name, content in files.items()
            )
        )
    ):
        raise ValueError(f"Won't change an unrelated or modified plugin at {path}")
    if action == "status":
        return "Installed" if path.exists() else "Not installed"
    if action == "remove":
        if path.exists():
            for name in files:
                (path / name).unlink()
            path.rmdir()
        return "Removed"
    if not path.exists():
        path.mkdir(parents=True)
        for name, content in files.items():
            with (path / name).open("x") as output:
                output.write(content)
    return "Installed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "remove"))
    args = parser.parse_args()
    try:
        print(register(args.action), plugin_path())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.action != "status":
        print("Restart OpenCode or run opencode reload when your sessions are idle.")


if __name__ == "__main__":
    main()
