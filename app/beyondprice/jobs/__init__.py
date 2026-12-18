"""Local durable research jobs. This module performs no network or provider calls."""
from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from uuid import uuid4


class ConflictError(Exception):
    """A request conflicts with a durable idempotency key or job state."""


class ActiveResearchError(ConflictError):
    """A different research request is already active for this instrument."""


class HistoryConflictError(ConflictError):
    """Another editor changed this history display record."""


class HistoryActiveError(ConflictError):
    """Only terminal research can be managed as history."""


class NotFoundError(Exception):
    """The requested object does not exist in the authenticated scope."""


class InvalidCursorError(ValueError):
    """The cursor is invalid or was issued for a different job."""


_TERMINAL = frozenset({"succeeded", "partial", "failed", "cancelled"})
RECENT_RUNS_LIMIT = 30
RECOVERY_ACTIVE_LIMIT = 30
HISTORY_PAGE_SIZE = 20
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS research_runs (
        run_id TEXT PRIMARY KEY, scope TEXT NOT NULL, idempotency_key TEXT NOT NULL,
        payload TEXT NOT NULL, result TEXT, created_at TEXT NOT NULL, instrument_id TEXT, question TEXT,
        UNIQUE (scope, idempotency_key)
    )""",
    """CREATE TABLE IF NOT EXISTS jobs (
        job_id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE
            REFERENCES research_runs(run_id),
        status TEXT NOT NULL CHECK(status IN (
            'queued','running','cancel_requested','succeeded','partial','failed','cancelled'
        )),
        attempt INTEGER NOT NULL DEFAULT 0, owner TEXT, claim_token TEXT, lease_until REAL,
        event_seq INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
    )""",
    """CREATE INDEX IF NOT EXISTS research_runs_recent
        ON research_runs(scope, created_at DESC, run_id DESC)""",
    """CREATE TABLE IF NOT EXISTS research_snapshots (
        scope TEXT NOT NULL, snapshot_id TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(scope, snapshot_id)
    )""",
    """CREATE TABLE IF NOT EXISTS research_history (
        run_id TEXT PRIMARY KEY REFERENCES research_runs(run_id),
        title TEXT, archived INTEGER NOT NULL CHECK(archived IN (0,1)),
        version INTEGER NOT NULL CHECK(version > 0)
    )""",
    """CREATE TABLE IF NOT EXISTS job_events (
        job_id TEXT NOT NULL REFERENCES jobs(job_id), sequence INTEGER NOT NULL,
        event_type TEXT NOT NULL, status TEXT NOT NULL, occurred_at TEXT NOT NULL,
        details TEXT NOT NULL, PRIMARY KEY(job_id, sequence)
    )""",
)


def _canonical_object(value: Any) -> str:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")

    def validate(item: Any, depth: int) -> None:
        if depth > 64:
            raise ValueError("JSON nesting exceeds limit")
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError("JSON object keys must be strings")
                validate(child, depth + 1)
        elif isinstance(item, list):
            for child in item:
                validate(child, depth + 1)
        elif not (item is None or isinstance(item, (str, bool, int, float))):
            raise ValueError("expected JSON values")

    validate(value, 0)
    encoded = json.dumps(value, sort_keys=True, indent=None, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False)
    if len(encoded) > 1_048_576:
        raise ValueError("JSON object exceeds 1 MiB")
    return encoded


def _label(value: Any, name: str) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or any(ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)):
        raise ValueError(f"{name} must be a nonempty text field of at most 256 characters")
    return value


def _time_text(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="microseconds")


def _encode_cursor(job_id: str, sequence: int) -> str:
    raw = f"1:{job_id}:{sequence}".encode("ascii")
    return urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(job_id: str, after: str | None) -> int:
    if after is None:
        return 0
    if not isinstance(after, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", after):
        raise InvalidCursorError("invalid event cursor")
    try:
        raw = urlsafe_b64decode(after + "=" * (-len(after) % 4))
        version, owner_job, value = raw.decode("ascii").split(":")
        if not re.fullmatch(r"[1-9][0-9]{0,18}", value):
            raise ValueError
        sequence = int(value)
        if (version != "1" or owner_job != job_id or sequence >= 2**63
                or _encode_cursor(job_id, sequence) != after):
            raise ValueError
    except (ValueError, UnicodeError) as exc:
        raise InvalidCursorError("invalid event cursor") from exc
    return sequence


def _history_binding(view: str, query: str) -> str:
    return sha256((view + "\0" + query).encode()).hexdigest()[:24]


def _history_cursor(view: str, query: str, created: str, run_id: str) -> str:
    return urlsafe_b64encode(f"1|{_history_binding(view, query)}|{created}|{run_id}".encode("ascii")).decode("ascii").rstrip("=")


def _history_after(view: str, query: str, cursor: str | None) -> tuple[str, str] | None:
    if cursor is None:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]{80,160}", cursor):
        raise InvalidCursorError("invalid history cursor")
    try:
        _, _, created, run_id = urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii").split("|")
        if not re.fullmatch(r"[a-f0-9]{32}", run_id):
            raise ValueError
        if _time_text(datetime.fromisoformat(created).timestamp()) != created:
            raise ValueError
        if _history_cursor(view, query, created, run_id) != cursor:
            raise ValueError
    except (ValueError, UnicodeError, OverflowError, OSError) as exc:
        raise InvalidCursorError("invalid history cursor") from exc
    return created, run_id


class JobRepository:
    """An on-disk SQLite repository; caller supplies an authenticated user scope.

    Each change uses one write transaction and connection per operation. Multiple
    local workers must share the same DB path. This does not coordinate jobs
    across distinct DBs or replace a broker for external side effects.
    """

    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time) -> None:
        if str(path) == ":memory:" or not str(path).strip():
            raise ValueError("a durable SQLite file path is required")
        self.path = Path(path).resolve()
        self._clock = clock
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL").fetchone()
            conn.execute("BEGIN IMMEDIATE")
            for statement in _SCHEMA:
                conn.execute(statement)
            self._ensure_search_fields(conn)

    @staticmethod
    def _ensure_search_fields(conn: sqlite3.Connection) -> None:
        fields = {row["name"] for row in conn.execute("PRAGMA table_info(research_runs)")}
        if "instrument_id" not in fields:
            conn.execute("ALTER TABLE research_runs ADD COLUMN instrument_id TEXT")
        if "question" not in fields:
            conn.execute("ALTER TABLE research_runs ADD COLUMN question TEXT")
        conn.execute("""CREATE INDEX IF NOT EXISTS research_runs_missing_question
                        ON research_runs(run_id) WHERE question IS NULL""")
        after = ""
        while rows := conn.execute(
            """SELECT run_id, payload FROM research_runs
               WHERE question IS NULL AND run_id>? ORDER BY run_id LIMIT 200""",
            (after,),
        ).fetchall():
            after = rows[-1]["run_id"]
            updates = []
            for row in rows:
                question = json.loads(row["payload"]).get("question")
                if isinstance(question, str) and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in question):
                    updates.append((question, row["run_id"]))
            conn.executemany("UPDATE research_runs SET question=? WHERE run_id=?", updates)
        # Existing databases (and rows written during a rollback to older code)
        # carry their instrument inside payload. Backfill once in bounded batches.
        conn.execute("""CREATE INDEX IF NOT EXISTS research_runs_missing_instrument
                        ON research_runs(run_id) WHERE instrument_id IS NULL""")
        after = ""
        while rows := conn.execute(
            """SELECT run_id, payload FROM research_runs
               WHERE instrument_id IS NULL AND run_id>? ORDER BY run_id LIMIT 200""",
            (after,),
        ).fetchall():
            after = rows[-1]["run_id"]
            updates = []
            for row in rows:
                instrument = json.loads(row["payload"]).get("instrument_id")
                if isinstance(instrument, str) and instrument:
                    updates.append((instrument, row["run_id"]))
            conn.executemany("UPDATE research_runs SET instrument_id=? WHERE run_id=?", updates)
        conn.execute("""CREATE INDEX IF NOT EXISTS research_runs_by_instrument
                        ON research_runs(scope, instrument_id, created_at DESC, run_id DESC)""")

    @contextmanager
    def _connection(self, begin: str | None = None) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10.0, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA synchronous=FULL")
            if begin:
                conn.execute(begin)
            yield conn
            if conn.in_transaction:
                conn.commit()
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def _now(self) -> float:
        epoch = self._clock()
        if not math.isfinite(epoch):
            raise ValueError("invalid repository clock")
        return epoch

    @staticmethod
    def _query_job(conn: sqlite3.Connection, scope: str, job_id: str) -> sqlite3.Row:
        row = conn.execute(
            """SELECT j.*, r.created_at, r.payload FROM jobs j JOIN research_runs r USING(run_id)
               WHERE j.job_id=? AND r.scope=?""",
            (job_id, scope),
        ).fetchone()
        if row is None:
            raise NotFoundError("job not found")
        return row

    @staticmethod
    def _job(row: sqlite3.Row) -> dict[str, Any]:
        fields = ("job_id", "run_id", "status", "attempt", "created_at", "updated_at")
        return {field: row[field] for field in fields}

    @staticmethod
    def _emit(conn: sqlite3.Connection, job_id: str, event_type: str, status: str,
              timestamp: str, *, details: dict[str, Any] | None = None) -> None:
        conn.execute("UPDATE jobs SET event_seq=event_seq+1, updated_at=? WHERE job_id=?",
                     (timestamp, job_id))
        conn.execute(
            """INSERT INTO job_events(job_id, sequence, event_type, status, occurred_at, details)
               SELECT job_id, event_seq, ?, ?, ?, ? FROM jobs WHERE job_id=?""",
            (event_type, status, timestamp, _canonical_object(details or {}), job_id),
        )

    def create(
        self, scope: str, idempotency_key: str, payload: dict[str, Any],
        *, exclusive_instrument: bool = False,
        snapshot_factory: Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Persist request, job and first event atomically, or return the existing IDs."""
        scope = _label(scope, "scope")
        idempotency_key = _label(idempotency_key, "idempotency key")
        encoded = _canonical_object(payload)
        instrument = payload.get("instrument_id")
        if exclusive_instrument:
            instrument = _label(instrument, "instrument")
        elif not isinstance(instrument, str) or not instrument:
            instrument = None
        question = payload.get("question")
        if not isinstance(question, str) or any(0xD800 <= ord(ch) <= 0xDFFF for ch in question):
            question = None
        with self._connection("BEGIN IMMEDIATE") as conn:
            existing = conn.execute(
                """SELECT r.run_id, j.job_id, j.status, r.payload
                   FROM research_runs r JOIN jobs j USING(run_id)
                   WHERE r.scope=? AND r.idempotency_key=?""",
                (scope, idempotency_key),
            ).fetchone()
            if existing is not None:
                if snapshot_factory is None:
                    same = existing["payload"] == encoded
                else:
                    saved = json.loads(existing["payload"])
                    point, venue = payload.get("as_of"), payload.get("venue")
                    same_input = saved.get("instrument_id") == instrument and saved.get("question") == question
                    if "submitted_venue" in saved:
                        # The original intent, not today's default or release,
                        # determines retries. Equivalent offsets are normalized
                        # before this transaction; omitted fields stay omitted.
                        same = (same_input and point == saved["requested_as_of"]
                                and venue == saved["submitted_venue"])
                    else:
                        # Legacy rows stored effective cutoff, but not original
                        # optional fields. Never change their saved snapshot.
                        same = same_input and point in (None, saved.get("as_of"))
                        if same and venue is not None:
                            same = snapshot_factory().get("snapshot_id") == saved.get("snapshot_id")
                if not same:
                    raise ConflictError("idempotency key already used with a different request")
                return {"run_id": existing["run_id"], "job_id": existing["job_id"],
                        "status": existing["status"], "replayed": True}

            if exclusive_instrument:
                active = conn.execute(
                    """SELECT 1 FROM jobs j JOIN research_runs r USING(run_id)
                       WHERE r.scope=? AND r.instrument_id=?
                         AND j.status IN ('queued','running','cancel_requested') LIMIT 1""",
                    (scope, instrument),
                ).fetchone()
                if active:
                    raise ActiveResearchError("research already active for this instrument")

            if snapshot_factory is not None:
                snapshot = snapshot_factory()
                sid = _label(snapshot["snapshot_id"], "snapshot ID")
                raw = _canonical_object(snapshot)
                conn.execute("""INSERT INTO research_snapshots(scope, snapshot_id, payload) VALUES (?, ?, ?)
                                ON CONFLICT(scope, snapshot_id) DO NOTHING""", (scope, sid, raw))
                stored = conn.execute(
                    "SELECT payload FROM research_snapshots WHERE scope=? AND snapshot_id=?", (scope, sid),
                ).fetchone()
                if stored["payload"] != raw:
                    raise ConflictError("frozen snapshot identity collision")
                encoded = _canonical_object({
                    "instrument_id": instrument, "question": question, "requested_as_of": payload.get("as_of"),
                    "submitted_venue": payload.get("venue"),
                    "as_of": snapshot["as_of"], "snapshot_id": sid, "snapshot_venue": snapshot["instrument"]["venue"],
                    "snapshot_hash": snapshot["snapshot_hash"],
                })

            run_id, job_id = uuid4().hex, uuid4().hex
            timestamp = _time_text(self._now())
            conn.execute(
                """INSERT INTO research_runs(run_id, scope, idempotency_key, payload, created_at, instrument_id, question)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (run_id, scope, idempotency_key, encoded, timestamp, instrument, question),
            )
            conn.execute("INSERT INTO jobs(job_id, run_id, status, updated_at) VALUES (?, ?, 'queued', ?)",
                         (job_id, run_id, timestamp))
            self._emit(conn, job_id, "queued", "queued", timestamp)
            return {"run_id": run_id, "job_id": job_id, "status": "queued", "replayed": False}

    def snapshot_record(self, scope: str, snapshot_id: str, *, legacy: bool = False) -> dict[str, Any] | None:
        """Read a captured snapshot in-scope; optionally recognize exact legacy references.

        None is reserved for an unpinned legacy ID referenced by an in-scope run.
        Missing and corrupt captured rows must never fall back to current fixtures.
        """
        scope = _label(scope, "scope")
        with self._connection("BEGIN") as conn:
            row = conn.execute(
                "SELECT payload FROM research_snapshots WHERE scope=? AND snapshot_id=?", (scope, snapshot_id),
            ).fetchone()
            if row is not None:
                result = json.loads(row["payload"])
                if not isinstance(result, dict):
                    raise NotFoundError("invalid stored snapshot")
                return result
            if legacy:
                reference = conn.execute(
                    """SELECT MAX(CASE WHEN json_type(payload,'$.snapshot_venue') IS NOT NULL
                                        THEN 1 ELSE 0 END) AS pinned
                       FROM research_runs WHERE scope=? AND json_extract(payload,'$.snapshot_id')=?""",
                    (scope, snapshot_id),
                ).fetchone()
                if reference["pinned"] == 0:
                    return None
            raise NotFoundError("snapshot not found")

    def get_run(self, scope: str, run_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            row = conn.execute(
                """SELECT r.run_id, j.job_id, j.status, r.payload, r.result,
                          r.created_at, j.updated_at
                   FROM research_runs r JOIN jobs j USING(run_id)
                   WHERE r.run_id=? AND r.scope=?""",
                (run_id, _label(scope, "scope")),
            ).fetchone()
            if row is None:
                raise NotFoundError("research run not found")
            result = dict(row)
            result["payload"] = json.loads(row["payload"])
            result["result"] = json.loads(row["result"]) if row["result"] is not None else None
            return result

    def recent_runs(self, scope: str) -> list[dict[str, Any]]:
        """Return bounded terminal run summaries, not result or operational metadata."""
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT r.run_id, j.job_id, j.status, r.created_at, r.payload
                   FROM research_runs r JOIN jobs j USING(run_id)
                   WHERE r.scope=? AND j.status IN ('succeeded','partial','failed','cancelled')
                     AND NOT EXISTS (SELECT 1 FROM research_history h WHERE h.run_id=r.run_id AND h.archived=1)
                   ORDER BY r.created_at DESC, r.run_id DESC LIMIT ?""",
                (_label(scope, "scope"), RECENT_RUNS_LIMIT),
            ).fetchall()
        return [summary for row in rows if (summary := self._summary(row)) is not None]

    @staticmethod
    def _summary(row: sqlite3.Row) -> dict[str, Any] | None:
        fields = ("run_id", "job_id", "status", "created_at")
        payload = json.loads(row["payload"])
        instrument, question, point = (
            payload.get("instrument_id"), payload.get("question"), payload.get("as_of"),
        )
        if not all(isinstance(field, str) and field for field in (instrument, question, point)):
            return None
        return {
            **{field: row[field] for field in fields},
            "instrument_id": instrument[:360], "question": question[:500], "as_of": point[:64],
        }

    def history_page(self, scope: str, view: str, query: str, cursor: str | None) -> dict[str, Any]:
        scope = _label(scope, "scope")
        if view not in {"recent", "archived"} or len(query) > 80 or any(
                ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in query):
            raise ValueError("invalid history search")
        query = query.strip()
        after = _history_after(view, query, cursor)
        where = ["r.scope=?", "j.status IN ('succeeded','partial','failed','cancelled')",
                 "COALESCE(h.archived,0)=?", "r.instrument_id IS NOT NULL", "r.question IS NOT NULL"]
        params: list[Any] = [scope, int(view == "archived")]
        if query:
            where.append("""(instr(lower(COALESCE(h.title,'')),lower(?))>0 OR
                             instr(lower(r.question),lower(?))>0 OR instr(lower(r.instrument_id),lower(?))>0)""")
            params.extend([query] * 3)
        if after:
            where.append("(r.created_at, r.run_id) < (?, ?)")
            params.extend(after)
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT r.run_id, j.job_id, j.status, r.created_at, r.payload, h.title,
                          COALESCE(h.archived,0) AS archived, COALESCE(h.version,0) AS version
                   FROM research_runs r JOIN jobs j USING(run_id) LEFT JOIN research_history h USING(run_id)
                   WHERE """ + " AND ".join(where) +
                """ ORDER BY r.created_at DESC, r.run_id DESC LIMIT ?""", (*params, HISTORY_PAGE_SIZE + 1),
            ).fetchall()
        visible = rows[:HISTORY_PAGE_SIZE]
        runs = [entry for row in visible if (entry := self._history_summary(row)) is not None]
        next_cursor = None
        if len(rows) > HISTORY_PAGE_SIZE:
            last = visible[-1]
            next_cursor = _history_cursor(view, query, last["created_at"], last["run_id"])
        return {"runs": runs, "next_cursor": next_cursor}

    @classmethod
    def _history_summary(cls, row: sqlite3.Row) -> dict[str, Any] | None:
        summary = cls._summary(row)
        if summary is None:
            return None
        return {**summary, "title": row["title"], "archived": bool(row["archived"]), "version": row["version"]}

    def edit_history(self, scope: str, run_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        scope = _label(scope, "scope")
        run_id = _label(run_id, "run ID")
        expected = patch.get("version")
        if (set(patch) not in ({"version", "title"}, {"version", "archived"})
                or type(expected) is not int or not 0 <= expected < 2**53 - 1):
            raise ValueError("invalid history edit")
        if "title" in patch and patch["title"] is not None:
            title = _label(patch["title"], "display title").strip()
            if len(title) > 80:
                raise ValueError("display title exceeds 80 characters")
        else:
            title = patch.get("title")
        if "archived" in patch and type(patch["archived"]) is not bool:
            raise ValueError("invalid archive flag")

        with self._connection("BEGIN IMMEDIATE") as conn:
            row = conn.execute(
                """SELECT r.run_id, j.job_id, j.status, r.created_at, r.payload, h.title,
                          COALESCE(h.archived,0) AS archived, COALESCE(h.version,0) AS version
                   FROM research_runs r JOIN jobs j USING(run_id) LEFT JOIN research_history h USING(run_id)
                   WHERE r.scope=? AND r.run_id=?""",
                (scope, run_id),
            ).fetchone()
            if row is None:
                raise NotFoundError("research run not found")
            if row["status"] not in _TERMINAL:
                raise HistoryActiveError("research is not terminal")
            if row["version"] != expected:
                raise HistoryConflictError("history metadata version changed")
            summary = self._history_summary(row)
            if summary is None:
                raise NotFoundError("research record cannot be presented")
            title = title if "title" in patch else summary["title"]
            archived = patch.get("archived", summary["archived"])
            if title == summary["title"] and archived == summary["archived"]:
                return summary
            version = expected + 1
            conn.execute(
                """INSERT INTO research_history (run_id,title,archived,version) VALUES (?,?,?,?)
                   ON CONFLICT(run_id) DO UPDATE SET title=excluded.title, archived=excluded.archived,
                                                    version=excluded.version""",
                (run_id,title,int(archived),version),
            )
            return {**summary, "title": title, "archived": archived, "version": version}

    def workspace_runs(self, scope: str, instruments: set[str]) -> dict[str, Any]:
        """One read snapshot: active jobs and latest terminal per known instrument."""
        scope = _label(scope, "scope")
        with self._connection("BEGIN") as conn:
            active = conn.execute(
                """SELECT r.run_id, j.job_id, j.status, r.created_at, r.payload
                   FROM research_runs r JOIN jobs j USING(run_id)
                   WHERE r.scope=? AND j.status IN ('queued','running','cancel_requested')
                   ORDER BY r.created_at DESC, r.run_id DESC LIMIT ?""",
                (scope, RECOVERY_ACTIVE_LIMIT + 1),
            ).fetchall()
            active_runs = [self._summary(row) for row in active[:RECOVERY_ACTIVE_LIMIT]]
            if any(row is None or row["instrument_id"] not in instruments for row in active_runs):
                raise RuntimeError("unrecognized active research record")
            latest = []
            for instrument_id in instruments:
                row = conn.execute(
                    """SELECT r.run_id, j.job_id, j.status, r.created_at, r.payload
                       FROM research_runs r JOIN jobs j USING(run_id)
                       WHERE r.scope=? AND r.instrument_id=?
                         AND j.status IN ('succeeded','partial','failed','cancelled')
                         AND NOT EXISTS (SELECT 1 FROM research_history h WHERE h.run_id=r.run_id AND h.archived=1)
                       ORDER BY r.created_at DESC, r.run_id DESC LIMIT 1""",
                    (scope, instrument_id),
                ).fetchone()
                if row is not None:
                    summary = self._summary(row)
                    if not summary or summary["instrument_id"] != instrument_id:
                        raise RuntimeError("unrecognized completed research record")
                    latest.append(summary)
        latest.sort(key=lambda r: (r["created_at"], r["run_id"]), reverse=True)
        return {"active": active_runs, "latest": latest,
                "overflow": len(active) > RECOVERY_ACTIVE_LIMIT}

    def get_job(self, scope: str, job_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            return self._job(self._query_job(conn, _label(scope, "scope"), job_id))

    def events(self, scope: str, job_id: str, after: str | None = None,
               limit: int = 100) -> dict[str, Any]:
        """Read committed events in per-job order; the cursor is not an authorization token."""
        if type(limit) is not int or not (1 <= limit <= 100):
            raise ValueError("limit must be an integer in 1..100")
        with self._connection("BEGIN") as conn:
            job = self._query_job(conn, _label(scope, "scope"), job_id)
            seq = _decode_cursor(job_id, after)
            if seq > job["event_seq"]:
                raise InvalidCursorError("invalid event cursor")
            rows = conn.execute(
                """SELECT sequence, event_type AS type, status, occurred_at, details FROM job_events
                   WHERE job_id=? AND sequence>? ORDER BY sequence LIMIT ?""",
                (job_id, seq, limit),
            ).fetchall()
            items = [dict(row, details=json.loads(row["details"])) for row in rows]
            cursor = _encode_cursor(job_id, items[-1]["sequence"]) if items else after
            return {"events": items, "next_cursor": cursor}

    def pending(self, scope: str, limit: int = 20) -> list[str]:
        """List local work ready for claim or cancellation recovery, in stable order."""
        if type(limit) is not int or not (1 <= limit <= 100):
            raise ValueError("limit must be an integer in 1..100")
        with self._connection() as conn:
            epoch = self._now()
            rows = conn.execute(
                """SELECT j.job_id FROM jobs j JOIN research_runs r USING(run_id)
                   WHERE r.scope=? AND (j.status='queued' OR
                     (j.status IN ('running','cancel_requested') AND
                      (j.lease_until IS NULL OR j.lease_until<=?)))
                   ORDER BY r.created_at, j.job_id LIMIT ?""",
                (_label(scope, "scope"), epoch, limit),
            )
            return [row["job_id"] for row in rows]

    def claim(self, scope: str, job_id: str, owner: str,
              lease_seconds: float = 30) -> dict[str, Any] | None:
        """Claim a queued job or recover a job whose previous lease expired.

        Returns None when another worker is live or the job is terminal. An
        abandoned cancel request is finalized instead of rerunning its work.
        """
        scope, owner = _label(scope, "scope"), _label(owner, "owner")
        if (type(lease_seconds) not in (int, float)
                or not 0 < lease_seconds <= 3600):
            raise ValueError("lease_seconds must be in (0, 3600]")
        with self._connection("BEGIN IMMEDIATE") as conn:
            row = self._query_job(conn, scope, job_id)
            epoch = self._now()
            timestamp = _time_text(epoch)
            status = row["status"]
            expired = row["lease_until"] is None or row["lease_until"] <= epoch
            if status == "cancel_requested" and expired:
                self._set_terminal(conn, row, "cancelled", timestamp, None)
                return None
            if status != "queued" and not (status == "running" and expired):
                return None

            token = uuid4().hex
            attempt = row["attempt"] + 1
            conn.execute(
                """UPDATE jobs SET status='running', attempt=?, owner=?, claim_token=?,
                                   lease_until=? WHERE job_id=?""",
                (attempt, owner, token, epoch + lease_seconds, job_id),
            )
            self._emit(conn, job_id, "reclaimed" if status == "running" else "running",
                       "running", timestamp, details={"attempt": attempt})
            return {**self._job(self._query_job(conn, scope, job_id)), "claim_token": token,
                    "payload": json.loads(row["payload"])}

    def request_cancel(self, scope: str, job_id: str) -> dict[str, Any]:
        """Cancel queued work immediately; request a cooperative stop for running work."""
        scope = _label(scope, "scope")
        with self._connection("BEGIN IMMEDIATE") as conn:
            row = self._query_job(conn, scope, job_id)
            if row["status"] in _TERMINAL:
                return self._job(row)
            epoch = self._now()
            timestamp = _time_text(epoch)
            if row["status"] == "queued" or row["lease_until"] is None or row["lease_until"] <= epoch:
                self._set_terminal(conn, row, "cancelled", timestamp, None)
            elif row["status"] == "running":
                conn.execute("UPDATE jobs SET status='cancel_requested' WHERE job_id=?", (job_id,))
                self._emit(conn, job_id, "cancel_requested", "cancel_requested", timestamp)
            return self._job(self._query_job(conn, scope, job_id))

    def finish(self, scope: str, job_id: str, claim_token: str,
               status: str = "succeeded", result: dict[str, Any] | None = None) -> dict[str, Any]:
        """Persist a terminal result only while this exact worker lease is current."""
        if not isinstance(status, str) or status not in _TERMINAL:
            raise ValueError("invalid terminal job status")
        if status == "cancelled" and result is not None:
            raise ValueError("cancelled jobs cannot publish a result")
        encoded = _canonical_object(result) if result is not None else None
        scope = _label(scope, "scope")
        with self._connection("BEGIN IMMEDIATE") as conn:
            row = self._query_job(conn, scope, job_id)
            epoch = self._now()
            if (row["status"] not in {"running", "cancel_requested"}
                    or not isinstance(claim_token, str) or not claim_token
                    or row["claim_token"] != claim_token
                    or row["lease_until"] is None or row["lease_until"] <= epoch):
                raise ConflictError("job claim expired, changed or is not active")
            if row["status"] == "cancel_requested" and status != "cancelled":
                raise ConflictError("job has a cancellation request")
            if row["status"] == "running" and status == "cancelled":
                raise ConflictError("job has no cancellation request")
            self._set_terminal(conn, row, status, _time_text(epoch), encoded)
            return self._job(self._query_job(conn, scope, job_id))

    def _set_terminal(self, conn: sqlite3.Connection, row: sqlite3.Row, status: str,
                      timestamp: str, encoded_result: str | None) -> None:
        conn.execute(
            """UPDATE jobs SET status=?, owner=NULL, claim_token=NULL, lease_until=NULL
               WHERE job_id=?""",
            (status, row["job_id"]),
        )
        conn.execute("UPDATE research_runs SET result=? WHERE run_id=?",
                     (encoded_result, row["run_id"]))
        self._emit(conn, row["job_id"], status, status, timestamp)


__all__ = ["JobRepository", "ConflictError", "NotFoundError", "InvalidCursorError"]
