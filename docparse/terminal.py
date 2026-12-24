"""Run the native OpenCode terminal with the manual browser provider."""

import argparse
import json
import os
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
        queue.publish(None, "Answer received" if "text" in parsed else "Check OpenCode")
        return None
    for path in sorted(folder.glob("*.request")):
        if path.with_suffix(".reply").exists():
            continue
        try:
            request = json.loads(path.read_text())
        except FileNotFoundError:
            continue
        queue.publish(
            request,
            "Continue same chat" if request["continuation"] else "Start in fresh chat",
        )
        return request
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("-p", "--prompt")
    args = parser.parse_args()
    root = args.project.resolve()
    if not root.is_dir():
        parser.error("Choose an existing project directory.")
    exe = shutil.which("opencode") or str(Path.home() / ".opencode/bin/opencode")
    cmd = [exe, "--standalone"]
    if args.prompt:
        cmd.extend(["--prompt", args.prompt])
    with tempfile.TemporaryDirectory(prefix="webagent-terminal-") as tmp:
        folder = Path(tmp)
        setup(folder, root, coding=True, interactive=True)
        env = dict(
            os.environ,
            WEBAGENT_INBOX=tmp,
            WEBAGENT_ROOT=str(root),
            WEBAGENT_MODE="coding",
            OPENCODE_CONFIG=str(folder / "opencode.json"),
        )
        try:
            queue = RelayQueue(interactive=True)
        except BlockingIOError:
            parser.error("Stop sharing in the other WebAgent window first.")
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
