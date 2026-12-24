"""OpenCode plugin helper. The parent owns stdin and the private relay lifetime."""

import json
import select
import sys
import tempfile
from pathlib import Path

from .relay_bridge import RelayQueue
from .terminal import poll, state_directory


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="webagent-native-") as tmp:
        folder = Path(tmp)
        try:
            queue = RelayQueue(interactive=True)
        except BlockingIOError:
            print(
                json.dumps(
                    {
                        "error": "WebAgent is busy. Close the other relay or stop sharing first."
                    }
                ),
                flush=True,
            )
            return
        try:
            queue.coding = True
            queue.publish(None, "Ready")
            print(
                json.dumps({"folder": tmp, "state": str(state_directory(root))}),
                flush=True,
            )
            current = None
            while not select.select([sys.stdin], [], [], 0.1)[0]:
                current = poll(folder, queue, current)
        finally:
            queue.close()


if __name__ == "__main__":
    main()
