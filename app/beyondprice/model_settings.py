"""Local model preferences and exact, provider-reported token accounting."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import sqlite3
from threading import RLock
from urllib.parse import urlsplit


class ModelSettingsError(ValueError):
    """A bounded local error; never includes credentials or provider output."""


def _label(value, maximum):
    return isinstance(value, str) and 1 <= len(value) <= maximum and value == value.strip() and value.isprintable()


def _endpoint(value):
    if not _label(value, 500) or any(ch in value for ch in "\\?#") or any(ch.isspace() for ch in value):
        raise ModelSettingsError()
    parsed = urlsplit(value)
    if (not parsed.hostname or parsed.username is not None or parsed.password is not None
            or parsed.scheme not in {"http", "https"} or (parsed.port is not None and parsed.port < 1)):
        raise ModelSettingsError()
    if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise ModelSettingsError()
    return value.rstrip("/")


class ModelSettings:
    def __init__(self, workspace: Path):
        self.path = workspace.with_name("model-settings.sqlite3")
        self._lock = RLock()
        self._api_key = None
        with closing(self._db()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS model_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    provider TEXT NOT NULL, endpoint TEXT NOT NULL, model TEXT NOT NULL,
                    credential TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_usage (
                    call_id TEXT PRIMARY KEY, day_utc TEXT NOT NULL, provider TEXT NOT NULL,
                    model TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER
                );
                CREATE INDEX IF NOT EXISTS model_usage_day ON model_usage(day_utc);
            """)

    def _db(self):
        return sqlite3.connect(self.path, timeout=3)

    def _profile(self):
        with closing(self._db()) as db:
            row = db.execute("SELECT provider, endpoint, model, credential FROM model_profile WHERE id=1").fetchone()
        return dict(zip(("provider", "endpoint", "model", "credential"), row)) if row else None

    def _credential(self, choice):
        if choice == "session":
            return self._api_key
        if choice == "environment":
            return os.environ.get("BP_MODEL_API_KEY") or None
        return None

    def status(self):
        with self._lock:
            profile = self._profile()
            return {"profile": profile, "key_configured": bool(profile and self._credential(profile["credential"])),
                    "research_integration": "not_connected"}

    def configure(self, payload):
        with self._lock, closing(self._db()) as db, db:
            action = payload.get("action")
            if action == "clear" and set(payload) == {"action"}:
                db.execute("DELETE FROM model_profile WHERE id=1")
                db.commit()
                self._api_key = None
            else:
                if (action != "save" or set(payload) != {"action", "provider", "endpoint", "model", "credential", "api_key"}):
                    raise ModelSettingsError()
                provider, endpoint, model, credential, api_key = (
                    payload[k] for k in ("provider", "endpoint", "model", "credential", "api_key")
                )
                if (provider not in ("openai_compatible", "ollama") or not _label(model, 160)
                        or credential not in ("session", "environment", "none")
                        or not isinstance(api_key, str) or (api_key and not re.fullmatch(r"[\x21-\x7e]{1,1024}", api_key))):
                    raise ModelSettingsError()
                try:
                    endpoint = _endpoint(endpoint)
                except ValueError:
                    raise ModelSettingsError() from None
                old = self._profile()
                same = old and (provider, endpoint, model) == (old["provider"], old["endpoint"], old["model"])
                if credential != "session" and api_key:
                    raise ModelSettingsError()
                new_key = (api_key or (self._api_key if same else None)) if credential == "session" else None
                db.execute("INSERT OR REPLACE INTO model_profile(id,provider,endpoint,model,credential) VALUES(1,?,?,?,?)",
                           (provider, endpoint, model, credential))
                db.commit()
                self._api_key = new_key
        return self.status()

    def record_reported_usage(self, *, call_id, provider, model, input_tokens=None,
                              output_tokens=None, total_tokens=None, completed_at=None):
        """Internal caller hook. Normalize semantic fields in the eventual adapter; never estimate.

        Replay the same immutable receipt safely; a differing replay is rejected.
        Missing counts stay null. No prompts, URLs, user data or cost guesses are stored.
        """
        counts = (input_tokens, output_tokens, total_tokens)
        if (not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", call_id)
                or provider not in ("openai_compatible", "ollama") or not _label(model, 160)
                or all(v is None for v in counts)
                or any(v is not None and (type(v) is not int or not 0 <= v <= 1_000_000_000) for v in counts)):
            raise ModelSettingsError()
        stamp = completed_at if completed_at is not None else datetime.now(timezone.utc)
        if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
            raise ModelSettingsError()
        record = (call_id, stamp.astimezone(timezone.utc).date().isoformat(), provider, model, *counts)
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM model_usage WHERE call_id=?", (call_id,)).fetchone()
            if prior:
                if prior != record:
                    raise ModelSettingsError()
                return False
            db.execute("INSERT INTO model_usage VALUES(?,?,?,?,?,?,?)", record)
            return True

    def usage(self):
        today = datetime.now(timezone.utc).date()
        since = (today - timedelta(days=29)).isoformat()
        through = today.isoformat()
        group_columns = ("calls", "input_tokens", "output_tokens", "total_tokens",
                         "input_reported", "output_reported", "total_reported")
        aggregates = "COUNT(*), SUM(input_tokens), SUM(output_tokens), SUM(total_tokens), COUNT(input_tokens), COUNT(output_tokens), COUNT(total_tokens)"
        with closing(self._db()) as db, db:
            db.execute("BEGIN")
            total = db.execute("SELECT " + aggregates + " FROM model_usage WHERE day_utc BETWEEN ? AND ?",
                               (since, through)).fetchone()
            daily = db.execute("SELECT day_utc," + aggregates + " FROM model_usage WHERE day_utc BETWEEN ? AND ? "
                               "GROUP BY day_utc ORDER BY day_utc DESC", (since, through)).fetchall()
            models = db.execute("SELECT provider,model," + aggregates + " FROM model_usage WHERE day_utc BETWEEN ? AND ? "
                                "GROUP BY provider,model ORDER BY COUNT(*) DESC,provider,model LIMIT 12",
                                (since, through)).fetchall()
        return {"from_utc": since, "through_utc": through, "totals": dict(zip(group_columns, total)),
                "daily": [dict(zip(("day_utc", *group_columns), row)) for row in daily],
                "models": [dict(zip(("provider", "model", *group_columns), row)) for row in models],
                "source": "provider_reported"}
