#!/usr/bin/env python3
"""Linux local queue and Brave Native Messaging host. No document files on disk."""

import fcntl
import hashlib
import json
import os
import secrets
import socket
import struct
import sys
import threading
import time
from pathlib import Path

ORIGIN = "chrome-extension://aijonhbooacjcjbbeomkldngdljkajfh/"
NAME = "org.webagent.queue"


MAX_FRAME = 512 * 1024


def endpoint():
    root = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    st = root.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError("A private XDG_RUNTIME_DIR is required")
    return str(root / "webagent-queue.sock")


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode()


def fingerprint(parts, scope="document"):
    """Include every boundary, so changing a later part invalidates early progress."""
    digest = hashlib.sha256()
    for part in (scope, *parts):
        raw = part.encode()
        digest.update(len(raw).to_bytes(8, "big"))
        digest.update(raw)
    return digest.hexdigest()


class Queue:
    def __init__(self, parts):
        self.parts = tuple(parts)
        self.key = fingerprint(self.parts)
        self.id = secrets.token_hex(12)
        self.path = Path(endpoint())
        self.lock = self.path.with_suffix(".lock").open("a")
        self.sock = socket.socket(socket.AF_UNIX)
        self.last_seen = None
        self.stop = threading.Event()
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if self.path.is_socket():
                self.path.unlink()  # abandoned by a previous process
            self.sock.bind(str(self.path))
            self.sock.listen(4)
            self.sock.settimeout(0.2)
        except OSError:
            self.sock.close()
            self.lock.close()
            raise
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while not self.stop.is_set():
            try:
                client, _ = self.sock.accept()
                with client:
                    client.settimeout(0.5)
                    data = client.makefile("rb").readline(MAX_FRAME + 1)
                    if len(data) > MAX_FRAME or self.stop.is_set():
                        continue
                    request = json.loads(data)
                    response = self.handle(request)
                    if request == {"ping": True}:
                        self.last_seen = time.monotonic()
                    if response is not None:
                        client.sendall(encode(response))
            except (ValueError, OSError, RecursionError):
                continue

    def connected(self):
        return self.last_seen is not None and time.monotonic() - self.last_seen < 3

    def handle(self, req):
        if req == {"ping": True}:
            return {"id": self.id}
        i = req.get("index") if isinstance(req, dict) else None
        if type(i) is int and 0 <= i < len(self.parts):
            return {
                "id": self.id,
                "key": self.key,
                "total": len(self.parts),
                "index": i,
                "text": self.parts[i],
            }

    def close(self):
        if self.stop.is_set():
            return
        self.stop.set()
        self.thread.join()
        self.sock.close()
        self.path.unlink(missing_ok=True)
        self.lock.close()
        self.parts = ()


def fetch(data):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        client.connect(endpoint())
        client.sendall(data + b"\n")
        return client.makefile("rb").read(1024 * 1024)


def install(action="install"):
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    folder = root / "BraveSoftware/Brave-Browser/NativeMessagingHosts"
    path = folder / (NAME + ".json")
    manifest = {
        "name": NAME,
        "description": "WebAgent document queue",
        "path": str(Path(__file__).resolve()),
        "type": "stdio",
        "allowed_origins": [ORIGIN],
    }
    if path.is_symlink() or (
        path.exists()
        and (not path.is_file() or json.loads(path.read_bytes()) != manifest)
    ):
        raise ValueError(f"Refusing to change another native host at {path}")
    if action == "status":
        return path.exists()
    if action == "remove":
        path.unlink(missing_ok=True)
        return
    if not os.access(manifest["path"], os.X_OK):
        raise ValueError(f"Restore executable permission on {manifest['path']}")
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(encode(manifest))
    print(path)


def main():
    if sys.argv[1:] == ["--install"]:
        try:
            install()
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc
        return
    if sys.argv[1:2] != [ORIGIN]:
        return
    src = sys.stdin.buffer
    while head := src.read(4):
        size = struct.unpack("=I", head)[0]
        if not 0 < size < MAX_FRAME:
            return
        try:
            reply = fetch(src.read(size))
        except OSError:
            reply = b""
        reply = (
            reply
            or b'{"error":"No active WebAgent connection. Choose a workflow below."}'
        )
        sys.stdout.buffer.write(struct.pack("=I", len(reply)) + reply)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
