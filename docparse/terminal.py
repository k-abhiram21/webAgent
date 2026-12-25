"""Run the native OpenCode terminal with the manual browser provider."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .exchange import parse_reply, setup, submit
from .relay_bridge import RelayQueue


def poll(folder, queue, current):
    if current:
        key = current["id"]
        if not (folder / (key + ".request")).exists():
            queue.receipt = ("", False)
            queue.publish(None, "Request withdrawn")
            return None
        text = queue.take(key)
        if text is None:
            return current
        try:
            parsed = parse_reply(current, text)
            submit(folder, current, text)
        except (ValueError, OSError, RecursionError):
            queue.publish(current, "Request changed. Review again")
            return current
        queue.receipt = ("", False)
        status = "Answer received" if "text" in parsed else "Check OpenCode"
        queue.publish(
            None,
            "Summary submitted · Check OpenCode" if current.get("summary") else status,
        )
        return None
    for path in sorted(folder.glob("*.request")):
        if path.with_suffix(".reply").exists():
            continue
        try:
            request = json.loads(path.read_text())
        except FileNotFoundError:
            continue
        status = (
            "Continue same chat" if request["continuation"] else "Start in fresh chat"
        )
        if request.get("summary"):
            status = "Summarize · " + status
        elif request.get("checkpoint") and not request["continuation"]:
            status = "Checkpoint · Start in fresh chat"
        elif request.get("outcome") and request["continuation"]:
            status = "Send results to the same chat"
        results = request.get("outcome", [])
        failed = sum(bool(r.get("failed")) for r in results)
        labels = {
            "read": "Read",
            "glob": "Find files",
            "grep": "Search",
            "shell": "Command",
            "write": "Write",
            "edit": "Edit",
        }
        names = ", ".join(
            dict.fromkeys(labels.get(r["tool"], r["tool"]) for r in results)
        )
        receipt = (
            f"{names} · {len(results) - failed} of {len(results)} succeeded"
            if results
            else ""
        )
        if failed:
            receipt += f" · {failed} failed. Check the results before retrying."
        if request.get("stopped"):
            receipt += " Remaining group stopped. Check OpenCode before retrying."
        queue.receipt = (receipt, bool(failed or request.get("stopped")))
        queue.publish(request, status)
        return request
    return None


def state_directory(root):
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    folder = (
        base / "webagent" / "sessions" / hashlib.sha256(os.fsencode(root)).hexdigest()
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def sessions(folder, exe, root):
    # A deleted ID passed to --session would silently create an empty session.
    listing = subprocess.run(
        [exe, "session", "list", "--standalone", "--format", "json", "-n", "10000"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    active = {
        s["id"] for s in json.loads(listing.stdout) if s.get("directory") == str(root)
    }

    return sorted(
        (
            p
            for p in folder.glob("ses_*.json")
            if p.stem in active and re.fullmatch(r"ses_[a-zA-Z0-9]+", p.stem)
        ),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("-p", "--prompt")
    parser.add_argument(
        "--context",
        type=int,
        default=128000,
        help="Local token budget, compact at 75 percent",
    )
    parser.add_argument(
        "--resume",
        nargs="?",
        const="latest",
        metavar="ID",
        help="Resume this project's last relay session or a listed ID",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List this project's relay sessions, newest first",
    )
    parser.add_argument(
        "--fresh-chat",
        action="store_true",
        help="Send the current OpenCode window to a new web conversation",
    )
    args = parser.parse_args()
    if not 16000 <= args.context <= 1000000:
        parser.error("--context must be between 16000 and 1000000")
    root = args.project.resolve()
    if not root.is_dir():
        parser.error("Choose an existing project directory.")
    exe = shutil.which("opencode") or str(Path.home() / ".opencode/bin/opencode")
    if not os.access(exe, os.X_OK):
        parser.error("OpenCode was not found. Install OpenCode or add it to PATH.")
    cmd = [exe, "--standalone"]
    state = state_directory(root)
    if args.list or args.resume:
        try:
            saved = sessions(state, exe, root)
        except (OSError, subprocess.SubprocessError, ValueError):
            parser.error("Could not list OpenCode sessions for this project.")
        if args.list:
            from datetime import datetime

            for item in saved:
                print(
                    item.stem,
                    datetime.fromtimestamp(item.stat().st_mtime).isoformat(
                        timespec="seconds"
                    ),
                )
            return 0
        if not saved:
            parser.error("No saved WebAgent session for this project.")
        sid = saved[0].stem if args.resume == "latest" else args.resume
        if sid not in {p.stem for p in saved}:
            parser.error("Unknown relay session for this project.")
        cmd.extend(["--session", sid])
    if args.prompt:
        cmd.extend(["--prompt", args.prompt])
    with tempfile.TemporaryDirectory(prefix="webagent-terminal-") as tmp:
        folder = Path(tmp)
        setup(folder, root, coding=True, interactive=True, context=args.context)
        env = dict(
            os.environ,
            # Recent model selections in OpenCode's model.json can override
            # the first prompt. Keep session data and project policies intact.
            XDG_STATE_HOME=str(folder / "state"),
            WEBAGENT_STATE=str(state),
            WEBAGENT_FRESH="1" if args.fresh_chat else "0",
            WEBAGENT_CONTEXT=str(args.context),
            WEBAGENT_INBOX=tmp,
            WEBAGENT_ROOT=str(root),
            WEBAGENT_MODE="coding",
            OPENCODE_CONFIG=str(folder / "opencode.json"),
            OPENCODE_CONFIG_CONTENT=json.dumps(
                {
                    "model": "webagent/relay",
                    "default_agent": "webagent-code",
                    "enabled_providers": ["webagent"],
                }
            ),
        )
        try:
            queue = RelayQueue(interactive=True)
        except BlockingIOError:
            parser.error("Stop sharing in the other WebAgent window first.")
        except OSError as exc:
            parser.error(f"Cannot open the local relay. Check XDG_RUNTIME_DIR. {exc}")
        try:
            queue.coding = True
            queue.publish(None, "Ready")
            current = None
            with subprocess.Popen(cmd, cwd=root, env=env) as proc:
                try:
                    while proc.poll() is None:
                        current = poll(folder, queue, current)
                        time.sleep(0.12)
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                return proc.returncode
        finally:
            queue.close()


if __name__ == "__main__":
    raise SystemExit(main())
