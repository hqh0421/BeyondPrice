"""Single-owner, loopback-only workspace, separate from credentials and quotes."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3

SECTIONS = ("watch", "notes", "layout", "display")
STOCK = re.compile(r"[0-9]{6}\.(?:SH|SZ)")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z")
OPTIONS = {
    "language": ("zh-CN", "en-US"),
    "zone": ("Asia/Shanghai", "Asia/Hong_Kong", "Asia/Singapore", "America/New_York", "Europe/London", "UTC", "local"),
    "clock": ("h23", "h12"),
    "chart": ("candles", "line"),
}
FLAGS = ("volume", "turnover", "ma5", "ma20")
MAX_BYTES = 1024 * 1024


class WorkspaceInvalid(ValueError):
    pass


class WorkspaceConflict(Exception):
    pass


def keys(obj, expected):
    return isinstance(obj, dict) and obj.keys() == set(expected)


def rev(value):
    return type(value) is int and 0 <= value < 2**53 - 1


def valid(section, value):
    if section == "watch":
        if not keys(value, ("symbols", "names")):
            return False
        symbols, names = value["symbols"], value["names"]
        if not isinstance(symbols, list) or not isinstance(names, dict) or not all(
            isinstance(k, str) and (k == "BTC-USDT" or STOCK.fullmatch(k)) for k in symbols
        ):
            return False
        scope = set(symbols)
        return len(scope) == len(symbols) and all(
            k in scope and STOCK.fullmatch(k) and isinstance(n, str)
            and 0 < len(n) <= 48 and re.search(r"[\u3400-\u9fff]", n)
            and n.isprintable() for k, n in names.items()
        )
    if section == "notes":
        if not isinstance(value, list) or len(value) > 100:
            return False
        for note in value:
            if not keys(note, ("text", "time")):
                return False
            msg, time = note["text"], note["time"]
            if (not isinstance(msg, str) or not msg.strip() or len(msg) > 500
                    or not isinstance(time, str) or not STAMP.fullmatch(time)):
                return False
            try:
                msg.encode("utf-8")
                datetime.fromisoformat(time)
            except (UnicodeError, ValueError):
                return False
        return True
    if section == "layout":
        return keys(value, ("tier",)) and value["tier"] in ("learn", "desk")
    if section == "display":
        return keys(value, (*OPTIONS, *FLAGS)) and all(
            value[k] in allowed for k, allowed in OPTIONS.items()
        ) and all(type(value[k]) is bool for k in FLAGS)
    return False


class Workspace:
    def __init__(self, repo_path):
        self.path = Path(repo_path).with_name("workspace.sqlite3")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=3, isolation_level=None)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS workspace_state (section TEXT PRIMARY KEY,"
                       " revision INTEGER NOT NULL CHECK(revision > 0), payload TEXT NOT NULL)")
            return db
        except BaseException:
            db.close()
            raise

    @staticmethod
    def _read(db):
        state = {s: {"revision": 0, "value": None} for s in SECTIONS}
        for section, revision, payload in db.execute("SELECT section, revision, payload FROM workspace_state"):
            value = json.loads(payload)
            if not valid(section, value) or not rev(revision):
                raise WorkspaceInvalid("invalid persisted workspace")
            state[section] = {"revision": revision, "value": value}
        return state

    def get(self):
        with closing(self._connect()) as db:
            return {"version": 1, "sections": self._read(db)}

    def write(self, changes):
        if (not isinstance(changes, dict) or not changes or set(changes) - set(SECTIONS)
                or not all(keys(item, ("revision", "value")) and rev(item["revision"])
                           and valid(section, item["value"]) for section, item in changes.items())):
            raise WorkspaceInvalid("invalid change")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read(db)
            if any(current[s]["revision"] != item["revision"] and current[s]["value"] != item["value"]
                   for s, item in changes.items()):
                raise WorkspaceConflict()
            proposed = {**{s: item["value"] for s, item in current.items()}, **{s: item["value"] for s, item in changes.items()}}
            if len(json.dumps(proposed, ensure_ascii=False, allow_nan=False).encode()) > MAX_BYTES:
                raise WorkspaceInvalid("workspace too large")
            for s, item in changes.items():
                if current[s]["value"] == item["value"]:
                    continue
                revision = current[s]["revision"] + 1
                if not rev(revision):
                    raise WorkspaceInvalid("workspace revision exhausted")
                db.execute("INSERT INTO workspace_state VALUES (?, ?, ?) ON CONFLICT(section) DO UPDATE "
                           "SET revision=excluded.revision, payload=excluded.payload",
                           (s, revision, json.dumps(item["value"], ensure_ascii=False, separators=(",", ":"))))
            return {"version": 1, "sections": self._read(db)}
