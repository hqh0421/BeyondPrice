
"""Small, append-only SQLite store for locally supplied, unverified research data."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from typing import Callable
from uuid import uuid4
import json
import re
import sqlite3

TRUST = "USER_SUPPLIED_UNVERIFIED"
MAX_PACKAGES = 25
MAX_LOGICAL_BYTES = 10 * 1024 * 1024
_HEX = re.compile(r"[a-f0-9]{64}", re.ASCII)
_RECEIPT = re.compile(r"[a-f0-9]{32}", re.ASCII)
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", re.ASCII)
_SCOPE = re.compile(r"[A-Za-z0-9_:-]{1,80}", re.ASCII)
_KEYS = ("trust", "pack_hash", "market", "symbol", "venue", "currency")
_MARKET = {"CN_A": ("CNY", "equity"), "BTC": ("USDT", "spot")}


class LocalPackError(ValueError):
    """Stable public data-store reason; never includes source data."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _canonical(value):
    try:
        if type(value) is not dict:
            raise TypeError
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError, UnicodeError, OverflowError):
        raise LocalPackError("LOCAL_DATA_INVALID") from None


def _digest(value):
    return sha256(value).hexdigest()


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def report_digest(report):
    return _digest(_canonical(report))


def _scope(value):
    if not _match(_SCOPE, value):
        raise LocalPackError("LOCAL_DATA_INVALID")
    return value


def _metadata(package):
    try:
        metadata = {k: package[k] for k in _KEYS}
    except KeyError:
        raise LocalPackError("LOCAL_DATA_INVALID") from None
    if any(type(v) is not str or not 1 <= len(v) <= 120 for v in metadata.values()):
        raise LocalPackError("LOCAL_DATA_INVALID")
    if (metadata["trust"] != TRUST or not _match(_HEX, metadata["pack_hash"])
         or metadata["market"] not in _MARKET
         or (metadata["currency"], package.get("instrument_type")) != _MARKET[metadata["market"]]
         or type(package.get("schema_version")) is not int or package["schema_version"] != 1):
        raise LocalPackError("LOCAL_DATA_INVALID")
    return metadata


def _validate(package, report):
    pack_bytes = _canonical(package)
    preview_bytes = _canonical(report)
    metadata = _metadata(package)
    if not compare_digest(metadata["pack_hash"], _digest(
            _canonical({k: v for k, v in package.items() if k != "pack_hash"}))):
        raise LocalPackError("LOCAL_DATA_INVALID")
    for k, v in metadata.items():
        if report.get(k) != v:
            raise LocalPackError("LOCAL_DATA_INVALID")
    if not _match(_UTC, report.get("as_of")):
        raise LocalPackError("LOCAL_DATA_INVALID")
    try:
        datetime.fromisoformat(report["as_of"].removesuffix("Z"))
    except ValueError:
        raise LocalPackError("LOCAL_DATA_INVALID") from None
    return metadata, pack_bytes, preview_bytes


def _seal(scope, receipt, created_at, metadata, pack_bytes, report_bytes, raw_hash):
    return _digest(_canonical({
        "storage_semantics": 1, "scope": scope, "receipt": receipt, "created_at": created_at,
        **metadata, "pack_payload_sha256": _digest(pack_bytes),
        "preview_sha256": _digest(report_bytes), "first_raw_sha256": raw_hash,
    }))


_SCHEMA = """
CREATE TABLE IF NOT EXISTS bp_local_data_packages_v1(
    scope TEXT NOT NULL,
    receipt TEXT NOT NULL,
    pack_hash TEXT NOT NULL,
    market TEXT NOT NULL,
    symbol TEXT NOT NULL,
    venue TEXT NOT NULL,
    currency TEXT NOT NULL,
    trust TEXT NOT NULL,
    created_at TEXT NOT NULL,
    pack_payload BLOB NOT NULL,
    report_payload BLOB NOT NULL,
    raw_sha256 TEXT NOT NULL,
    seal_sha256 TEXT NOT NULL,
    PRIMARY KEY(scope, receipt),
    UNIQUE(scope, pack_hash)
)
"""
_INDEX = """
CREATE INDEX IF NOT EXISTS bp_local_data_recent_v1
ON bp_local_data_packages_v1(scope, created_at DESC, receipt DESC)
"""


class LocalPackRepository:
    """Stores canonical normalized bytes and a frozen analysis, without raw input.

    All limits are for canonical logical payload bytes, not SQLite page/WAL file size.
    Use the application's existing private DB path and one fixed service scope.
    """
    def __init__(self, path, *, max_packages=MAX_PACKAGES, max_bytes=MAX_LOGICAL_BYTES,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        if not 1 <= max_packages <= MAX_PACKAGES or not 1 <= max_bytes <= MAX_LOGICAL_BYTES:
            raise ValueError("invalid local package limits")
        self.path = Path(path)
        self.clock = clock
        self.max_packages = max_packages
        self.max_bytes = max_bytes
        with self._txn(write=True) as conn:
            conn.execute(_SCHEMA)
            conn.execute(_INDEX)

    @contextmanager
    def _txn(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def save(self, scope, package, report, raw_sha256, *, expected_sha256=None,
             expected_report_sha256=None):
        scope = _scope(scope)
        if not _match(_HEX, raw_sha256):
            raise LocalPackError("LOCAL_DATA_INVALID")
        metadata, pack_bytes, report_bytes = _validate(package, report)
        pack_hash = metadata["pack_hash"]
        preview_hash = _digest(report_bytes)
        if (expected_sha256 is not None and
                (not _match(_HEX, expected_sha256) or not compare_digest(pack_hash, expected_sha256))):
            raise LocalPackError("LOCAL_DATA_PREVIEW_STALE")
        if (expected_report_sha256 is not None and
                (not _match(_HEX, expected_report_sha256) or not compare_digest(preview_hash, expected_report_sha256))):
            raise LocalPackError("LOCAL_DATA_PREVIEW_STALE")
        with self._txn(write=True) as conn:
            existing = conn.execute(
                "SELECT * FROM bp_local_data_packages_v1 WHERE scope=? AND pack_hash=?", (scope, pack_hash)
            ).fetchone()
            if existing is not None:
                item = self._load(existing)
                if not compare_digest(existing["pack_payload"], pack_bytes):
                    raise LocalPackError("LOCAL_DATA_CONFLICT")
                # An already-stored report is immutable, even if a later renderer produces different output.
                return {**{k: v for k, v in item.items() if k != "report"}, "reused": True}
            count, total = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(length(pack_payload)+length(report_payload)), 0)"
                " FROM bp_local_data_packages_v1"
            ).fetchone()
            if count >= self.max_packages or total + len(pack_bytes) + len(report_bytes) > self.max_bytes:
                raise LocalPackError("LOCAL_DATA_LIMIT")
            receipt = uuid4().hex
            time = self.clock()
            if not isinstance(time, datetime) or time.utcoffset() is None:
                raise LocalPackError("LOCAL_DATA_INVALID")
            created = time.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
            seal = _seal(scope, receipt, created, metadata, pack_bytes, report_bytes, raw_sha256)
            conn.execute(
                """INSERT INTO bp_local_data_packages_v1(scope,receipt,pack_hash,market,symbol,venue,currency,trust,
                   created_at,pack_payload,report_payload,raw_sha256,seal_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (scope, receipt, pack_hash, metadata["market"], metadata["symbol"], metadata["venue"],
                 metadata["currency"], metadata["trust"], created, pack_bytes, report_bytes, raw_sha256, seal))
            return {**metadata, "receipt": receipt, "created_at": created, "preview_sha256": preview_hash,
                    "as_of": report["as_of"], "reused": False}

    @staticmethod
    def _load(row):
        try:
            if (not _match(_RECEIPT, row["receipt"]) or not _match(_HEX, row["raw_sha256"])
                 or not _match(_HEX, row["seal_sha256"])
                 or type(row["pack_payload"]) is not bytes or type(row["report_payload"]) is not bytes):
                raise ValueError
            _scope(row["scope"])
            package, report = json.loads(row["pack_payload"]), json.loads(row["report_payload"])
            metadata, pack_bytes, report_bytes = _validate(package, report)
            if (not compare_digest(pack_bytes, row["pack_payload"])
                 or not compare_digest(report_bytes, row["report_payload"])
                 or any(row[k] != v for k, v in metadata.items())
                 or not compare_digest(row["seal_sha256"], _seal(row["scope"], row["receipt"],
                     row["created_at"], metadata, pack_bytes, report_bytes, row["raw_sha256"]))):
                raise ValueError
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            raise LocalPackError("LOCAL_DATA_UNAVAILABLE") from None
        return {**metadata, "receipt": row["receipt"], "created_at": row["created_at"],
                "preview_sha256": _digest(report_bytes), "as_of": report["as_of"], "report": report}

    def get(self, scope, receipt):
        scope = _scope(scope)
        if not _match(_RECEIPT, receipt):
            raise LocalPackError("LOCAL_DATA_UNAVAILABLE")
        with self._txn() as conn:
            row = conn.execute(
                "SELECT * FROM bp_local_data_packages_v1 WHERE scope=? AND receipt=?", (scope, receipt)
            ).fetchone()
            if row is None:
                raise LocalPackError("LOCAL_DATA_UNAVAILABLE")
            return self._load(row)

    def list(self, scope):
        scope = _scope(scope)
        items = []
        with self._txn() as conn:
            rows = conn.execute(
                "SELECT * FROM bp_local_data_packages_v1 WHERE scope=? ORDER BY created_at DESC, receipt DESC LIMIT ?",
                (scope, MAX_PACKAGES)
            )
            for row in rows:
                try:
                    item = self._load(row)
                except LocalPackError:
                    # Do not leak or render untrusted metadata for corrupt rows.
                    continue
                items.append({k: v for k, v in item.items() if k != "report"})
        return items
