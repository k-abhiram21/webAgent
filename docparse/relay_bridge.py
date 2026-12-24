"""Share a single relay session. Only the GUI thread submits approved replies."""

import secrets
import threading

from .bridge import Queue
from .chunks import split_message
from .exchange import parse_reply


class RelayQueue(Queue):
    def __init__(self):
        self.guard = threading.Lock()
        self.publish(None, "Ask a question in WebAgent")
        super().__init__([])

    def publish(self, request, status):
        parts = split_message(request["prompt"]) if request else []
        with self.guard:
            self.turn = secrets.token_hex(16)
            self.request = request
            self.status = status
            self.parts = parts
            self.review = self.approved = None

    def take(self, request_id):
        with self.guard:
            if self.request and self.request["id"] == request_id and self.approved:
                text = self.approved
                self.approved = None
                self.request = None
                return text

    def handle(self, req):
        if not isinstance(req, dict):
            return
        with self.guard:
            meta = dict(id=self.id, relay=True, turn=self.turn, status=self.status)
            if req.get("ping") is True:
                return meta
            if "index" in req:
                if not self.parts:
                    return dict(**meta, total=0)
                item = super().handle(req)
                return {**item, **meta} if item else {"error": "Part unavailable."}
            if req.get("turn") != self.turn or not self.request or self.approved:
                return {"error": "This turn is no longer accepting replies."}
            if req.get("action") == "review":
                self.review = None
                text = req.get("text")
                if not isinstance(text, str) or len(text) > 60000:
                    return {"error": "Paste up to 60,000 characters."}
                try:
                    data = parse_reply(self.request, text)
                except (ValueError, RecursionError) as exc:
                    return {"error": str(exc)}
                token = secrets.token_hex(16)
                self.review = (token, text)
                return {
                    "token": token,
                    "tool": data.get("tool"),
                    "args": data.get("args"),
                }
            if (
                req.get("action") == "approve"
                and self.review
                and req.get("token") == self.review[0]
            ):
                self.approved = self.review[1]
                self.review = None
                return {"accepted": True}
            return {"error": "Review the current reply again."}
