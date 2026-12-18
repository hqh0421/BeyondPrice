"""Bounded local-only drafts; not evidence and never sent to a model."""
from base64 import b64decode
from binascii import Error as Base64Error
from pathlib import PurePath
import re
from secrets import token_hex
from threading import BoundedSemaphore, Lock, Timer
from time import monotonic

from .ai_research import ResearchProblem

MAX_FILE = 2 * 1024 * 1024
MAX_BODY = ((MAX_FILE + 2) // 3) * 4 + 2048
_ID = re.compile(r"[a-f0-9]{32}")
_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown", ".csv": "text/csv",
}
_TEXT = frozenset({"text/plain", "text/markdown", "text/csv"})


def _accepted(raw, mime):
    if mime in _TEXT:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False
        return bool(text) and not any(c in "\x00\x1b" for c in text)
    if mime == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if mime == "image/webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return mime == "application/pdf" and raw.startswith(b"%PDF-")


class AiAttachments:
    def __init__(self, ttl=1800):
        self._ttl, self._items = ttl, {}
        self._bytes = 0
        self._lock = Lock()
        self.ingest = BoundedSemaphore(2)

    def _drop(self, key):
        record = self._items.pop(key, None)
        if record:
            self._bytes -= len(record[1])
            record[2].cancel()

    def _expire(self, key):
        with self._lock:
            self._drop(key)

    def apply(self, data):
        if not isinstance(data, dict):
            raise ResearchProblem(422, "AI_ATTACHMENT_INVALID")
        if data.get("action") == "discard" and data.keys() == {"action", "id"}:
            key = data["id"]
            if not isinstance(key, str) or not _ID.fullmatch(key):
                raise ResearchProblem(422, "AI_ATTACHMENT_INVALID")
            with self._lock:
                self._drop(key)
            return {"ok": True}
        if data.get("action") != "upload" or data.keys() != {"action", "name", "mime", "data"}:
            raise ResearchProblem(422, "AI_ATTACHMENT_INVALID")
        name, mime, content = data["name"], data["mime"], data["data"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 120 or not name.isprintable()
                or name != name.strip() or any(c in name for c in "/\\:\u202e")
                or not isinstance(mime, str) or _TYPES.get(PurePath(name).suffix.lower()) != mime):
            raise ResearchProblem(422, "AI_ATTACHMENT_TYPE")
        if not isinstance(content, str) or not 0 < len(content) <= ((MAX_FILE + 2) // 3) * 4:
            raise ResearchProblem(413, "AI_ATTACHMENT_SIZE")
        try:
            raw = b64decode(content, validate=True)
        except (ValueError, Base64Error):
            raise ResearchProblem(422, "AI_ATTACHMENT_INVALID") from None
        if not 0 < len(raw) <= MAX_FILE:
            raise ResearchProblem(413, "AI_ATTACHMENT_SIZE")
        if not _accepted(raw, mime):
            raise ResearchProblem(422, "AI_ATTACHMENT_TYPE")
        key = token_hex(16)
        with self._lock:
            now = monotonic()
            for stale in [k for k, r in self._items.items() if r[0] <= now]:
                self._drop(stale)
            if len(self._items) >= 24 or self._bytes + len(raw) > 16 * 1024 * 1024:
                raise ResearchProblem(429, "AI_ATTACHMENT_LIMIT")
            timer = Timer(self._ttl, self._expire, (key,))
            timer.daemon = True
            self._items[key] = (now + self._ttl, raw, timer)
            self._bytes += len(raw)
            try:
                timer.start()
            except RuntimeError:
                self._drop(key)
                raise ResearchProblem(503, "AI_ATTACHMENT_LIMIT") from None
        return {"id": key, "name": name, "mime": mime, "size": len(raw)}
