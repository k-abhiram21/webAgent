"""Share a single relay session. Only the active launcher submits approved replies."""

import json
import secrets
import threading

from .bridge import Queue, fingerprint
from .chunks import split_message
from .exchange import parse_reply


class RelayQueue(Queue):
    def __init__(self, *, interactive=False):
        self.interactive = interactive
        self.coding = False
        self.receipt = ("", False)
        self.previous = set()
        self.guard = threading.Lock()
        self.publish(None, "Ask a question in WebAgent")
        super().__init__([])

    def publish(self, request, status):
        expanded = bool(request and request.get("preferFull") and request.get("full"))
        parts = (
            split_message(request["full" if expanded else "prompt"]) if request else []
        )
        with self.guard:
            self.turn = secrets.token_hex(16)
            self.expanded = expanded
            self.request = request
            self.status = status
            self.parts = parts
            if request:
                self.key = fingerprint(parts, "relay:" + request["id"])
            self.review = self.approved = None

    def take(self, request_id):
        with self.guard:
            if self.request and self.request["id"] == request_id and self.approved:
                text = self.approved
                self.previous.add(self.review[2])
                self.review = self.approved = None
                self.request = None
                return text

    def handle(self, req):
        if not isinstance(req, dict):
            return
        with self.guard:
            message, failed = self.receipt
            current = self.request or {}
            meta = {
                "receipt": message,
                "failed": failed,
                "id": self.id,
                "relay": True,
                "coding": self.coding,
                "interactive": self.interactive,
                "canSwitch": bool(current.get("handoff")),
                "canExpand": bool(current.get("full")),
                "expanded": self.expanded,
                "remaining": len(current.get("remaining", [])),
                "summary": bool(current.get("summary")),
                "continuation": bool(current.get("continuation")),
                "checkpoint": bool(current.get("checkpoint")),
                "session": current.get("session"),
                "budget": current.get("budget"),
                "turn": self.turn,
                "status": self.status,
            }
            if req.get("ping") is True:
                return meta
            if "index" in req:
                if not self.parts:
                    return dict(**meta, total=0)
                item = super().handle(req)
                return {**item, **meta} if item else {"error": "Part unavailable."}
            if req.get("turn") != self.turn or not self.request or self.approved:
                return {"error": "This turn is no longer accepting replies."}
            if req.get("action") == "switch" and current.get("handoff"):
                # Replace the web-side turn, keeping the native request ID.
                self.parts = split_message(current["handoff"])
                self.key = fingerprint(self.parts, "relay:" + current["id"])
                self.turn = secrets.token_hex(16)
                self.expanded = False
                self.review = None
                self.status = "Start in fresh chat"
                self.request = dict(
                    current,
                    prompt=current["handoff"],
                    handoff=None,
                    continuation=False,
                    full=None,
                    preferFull=False,
                )
                return {"switched": True}
            if req.get("action") == "expand" and current.get("full"):
                self.review = None
                self.expanded = not self.expanded
                self.parts = split_message(
                    current["full" if self.expanded else "prompt"]
                )
                self.key = fingerprint(self.parts, "relay:" + current["id"])
                return dict(
                    super().handle({"index": 0}), **{**meta, "expanded": self.expanded}
                )
            if req.get("action") == "remaining" and current.get("remaining"):
                return {
                    "text": "<opencode:tools>\n"
                    + json.dumps(
                        current["remaining"], ensure_ascii=False, separators=(",", ":")
                    )
                    + "\n</opencode:tools>"
                }
            if req.get("action") == "review":
                self.review = None
                text = req.get("text")
                if not isinstance(text, str) or len(text) > 60000:
                    return {"error": "Paste up to 60,000 characters."}
                try:
                    data = parse_reply(self.request, text)
                except (ValueError, OSError, RecursionError) as exc:
                    return {"error": str(exc)}
                token = secrets.token_hex(16)
                data.pop("id")
                normalized = data.pop("normalized", False)
                signature = fingerprint([json.dumps(data, sort_keys=True)], "reply")
                self.review = (token, text, signature)
                return {
                    "normalized": normalized,
                    "token": token,
                    "duplicate": signature in self.previous,
                    "tool": "batch" if "calls" in data else data.get("tool"),
                    "args": data.get("calls", data.get("args")),
                }
            if (
                req.get("action") == "approve"
                and self.review
                and req.get("token") == self.review[0]
            ):
                if self.review[2] in self.previous and req.get("repeat") is not True:
                    return {"error": "Confirm the repeated reply before submitting."}
                self.approved = self.review[1]
                return {"accepted": True}
            return {"error": "Review the current reply again."}
