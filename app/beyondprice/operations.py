"""Low-cardinality, best-effort operational records, not the durable audit ledger."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import stat
import sys
from threading import Event, Thread


SCHEMA_VERSION = 1
MODULES = frozenset({"http", "worker"})
EVENTS = {
    "http": frozenset({"request"}),
    "worker": frozenset({"claimed", "reclaimed", "finished", "interrupted", "iteration_failed"}),
}
ERROR_CODES = frozenset({
    "VOICE_INVALID_WAV", "VOICE_INVALID_AUDIO", "VOICE_AUDIO_TOO_LONG", "VOICE_BUSY",
    "VOICE_UNAVAILABLE", "VOICE_NO_SPEECH", "VOICE_TIMEOUT", "VOICE_STREAM_EXPIRED",
    "AI_ATTACHMENT_INVALID", "AI_ATTACHMENT_TYPE", "AI_ATTACHMENT_SIZE", "AI_ATTACHMENT_LIMIT",
    "AI_RESEARCH_INVALID", "AI_RESEARCH_NOT_FOUND", "AI_RESEARCH_NO_EVIDENCE", "AI_RESEARCH_BUSY",
    "AI_RESEARCH_STORAGE_FULL", "AI_RESEARCH_MODEL_UNAVAILABLE", "AI_RESEARCH_INVALID_RESULT",
    "AI_RESEARCH_MODEL_TIMEOUT", "AI_RESEARCH_MODEL_AUTH_FAILED",
    "AI_RESEARCH_MODEL_RATE_LIMITED", "AI_RESEARCH_MODEL_NOT_FOUND",
    "AI_RESEARCH_MODEL_MISSING_KEY", "AI_RESEARCH_MODEL_ENDPOINT_ERROR",
    "AI_RESEARCH_MODEL_UNREACHABLE", "AI_RESEARCH_MODEL_BLOCKED",
    "AI_RESEARCH_MODEL_DNS_FAKE_IP", "AI_RESEARCH_MODEL_DNS_UNAVAILABLE",
    "AI_RESEARCH_MODEL_CONTEXT_INVALID", "AI_RESEARCH_MODEL_CONTEXT_INPUT_LIMIT",
    "AI_RESEARCH_MODEL_CONTEXT_EXCEEDED", "AI_RESEARCH_MODEL_PROFILE_CHANGED",
    "AI_RESEARCH_MODEL_BUSY", "AI_RESEARCH_MODEL_EMPTY_RESPONSE",
    "AI_RESEARCH_MODEL_TRUNCATED_RESPONSE", "AI_RESEARCH_MODEL_UNSUPPORTED",
    "AI_RESEARCH_MODEL_CLI_DISABLED", "AI_RESEARCH_MODEL_CLI_NOT_FOUND",
    "INVALID_TARGET", "METHOD_NOT_ALLOWED", "UNEXPECTED_QUERY", "INVALID_CURSOR", "NOT_FOUND",
    "INSTRUMENT_BUSY", "HISTORY_CONFLICT", "HISTORY_ACTIVE", "CONFLICT", "INVALID_REQUEST",
    "LOCAL_ERROR", "NON_LOCAL_HOST", "CROSS_ORIGIN", "CROSS_SITE", "INVALID_BODY", "BODY_TOO_LARGE",
    "JSON_REQUIRED", "INVALID_JSON", "NOT_READY", "UNEXPECTED_FIELDS", "INVALID_IDEMPOTENCY_KEY",
    "INVALID_QUESTION", "INVALID_INSTRUMENT", "INVALID_AS_OF", "INVALID_SCOPE", "INVALID_IDENTIFIER",
    "UNKNOWN_INSTRUMENT", "UNKNOWN_SNAPSHOT", "UNKNOWN_EVIDENCE", "CLIENT_DISCONNECTED",
    "LOCAL_DATA_INVALID", "LOCAL_DATA_UNAVAILABLE", "LOCAL_DATA_PREVIEW_STALE", "LOCAL_DATA_CONFLICT", "LOCAL_DATA_LIMIT",
    "LEDGER_INVALID", "LEDGER_NOT_CONFIGURED", "LEDGER_AUTH_REQUIRED", "LEDGER_SELECTION_EXPIRED", "LEDGER_LIMITED", "LEDGER_UNAVAILABLE", "LEDGER_BAD_RESPONSE",
    "LIVE_INVALID_ACTION", "LIVE_PROVIDER_LIMITED", "LIVE_PROVIDER_REJECTED", "LIVE_PROVIDER_UNAVAILABLE",
    "MODEL_SETTINGS_INVALID", "LIVE_SETTINGS_INVALID", "LIVE_SETTINGS_CHANGED",
    "LIVE_PROVIDER_INVALID", "LIVE_PROVIDER_NO_CLOSED_BARS", "OKX_PUBLIC_NOT_ENABLED",
    "OKX_READ_NOT_CONFIGURED", "OKX_ACCOUNT_ENVIRONMENT", "OKX_ACCOUNT_IP", "OKX_ACCOUNT_PASSPHRASE", "OKX_ACCOUNT_KEY", "OKX_ACCOUNT_SIGNATURE", "OKX_ACCOUNT_CLOCK",
    "OKX_ACCOUNT_READ_PERMISSION_REQUIRED", "OKX_ACCOUNT_DENIED",
    "OKX_ACCOUNT_RATE_LIMIT", "OKX_ACCOUNT_UPSTREAM_UNAVAILABLE", "OKX_ACCOUNT_INVALID_RESPONSE",
    "HITHINK_NOT_CONFIGURED", "HITHINK_NOT_AUTHORIZED", "HITHINK_INVALID_SCOPE", "HITHINK_NO_DATA",
    "HITHINK_RATE_LIMIT", "HITHINK_BAD_RESPONSE", "HITHINK_UPSTREAM_REJECTED", "HITHINK_UNAVAILABLE",
    "FROZEN_SNAPSHOT_SCOPE_MISMATCH", "FROZEN_SNAPSHOT_UNAVAILABLE", "RESEARCH_FAILED", "WORKER_LOOP_ERROR",
})
API = "/api/v1/"
EXACT_ROUTES = frozenset(API + name for name in (
    "ai-research", "ai-research/stream", "ai-research/turn", "ai-research/history", "ai-research/review", "ai-research/intent",
    "ai-attachments", "ai-voice/status", "ai-voice/transcribe", "ai-voice/stream/start",
    "health", "ready", "global-context", "index-quotes", "index-daily", "ledger/status", "ledger/authorize", "ledger/read", "models/settings", "models/usage", "notifications", "market-alerts", "workspace", "instruments", "research-history", "research-workspace", "research-runs",
    "local-data/preview", "local-data/packages", "live/status", "live/query", "live/settings", "live/accounts", "filing-version", "ticker-search", "ticker-labels",
))
TEMPLATED = {
    ('local-data', 3, '*'): 'local-data/packages/{receipt}',
    ("snapshots", 2, ""): "snapshots/{snapshot_id}",
    ("research-history", 2, ""): "research-history/{run_id}",
    ("research-runs", 2, ""): "research-runs/{run_id}",
    ("research-runs", 3, "evidence"): "research-runs/{run_id}/evidence",
    ("jobs", 2, ""): "jobs/{job_id}",
    ("jobs", 3, "events"): "jobs/{job_id}/events",
    ("jobs", 3, "cancel"): "jobs/{job_id}/cancel",
    ("ai-voice", 4, "chunk"): "ai-voice/stream/{id}/chunk",
    ("ai-voice", 4, "finish"): "ai-voice/stream/{id}/finish",
    ("ai-voice", 4, "cancel"): "ai-voice/stream/{id}/cancel",
}
ROUTES = EXACT_ROUTES | frozenset(API + template for template in TEMPLATED.values()) | {"/", "/static/*", "unmatched"}
JOB_STATES = frozenset({"running", "succeeded", "partial", "failed", "cancelled"})
OP_ROOT = "operational-v1"
DAY_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
FILE_PATTERN = re.compile(r"(http|worker)\.([0-9]{2})\.jsonl")
IDENT = re.compile(r"[a-f0-9]{32}")
MAX_LINE_BYTES = 1024


def route_template(path: str, method: str) -> str:
    """Never preserve path parameters, file names, or query strings."""
    if path == "/":
        return "/"
    if not path.startswith("/api/"):
        return "/static/*" if method in {"GET", "HEAD"} else "unmatched"
    path = path.rstrip("/")
    if path in EXACT_ROUTES:
        return path
    if not path.startswith(API):
        return "unmatched"
    tail = path[len(API):].split("/")
    if len(tail) == 3 and tail[:2] == ["local-data", "packages"]:
        return API + TEMPLATED[("local-data", 3, "*")]
    if len(tail) == 4 and tail[:2] == ["ai-voice", "stream"]:
        template = TEMPLATED.get(("ai-voice", 4, tail[-1]))
        return API + template if template is not None else "unmatched"
    template = TEMPLATED.get((tail[0], len(tail), tail[2] if len(tail) == 3 else ""))
    return API + template if template is not None else "unmatched"


def _is_id(value):
    return type(value) is str and IDENT.fullmatch(value) is not None


def _is_int(value, low, high):
    return type(value) is int and low <= value <= high


def _choice(value, choices):
    return type(value) is str and value in choices


FIELDS = {
    "request_id": _is_id, "run_id": _is_id, "job_id": _is_id,
    "route": lambda value: _choice(value, ROUTES),
    "method": lambda value: _choice(value, {"GET", "HEAD", "POST"}),
    "status": lambda value: _is_int(value, 100, 599),
    "job_status": lambda value: _choice(value, JOB_STATES),
    "attempt": lambda value: _is_int(value, 1, 2**31-1),
    "duration_ms": lambda value: _is_int(value, 0, 86_400_000),
    "error_code": lambda value: _choice(value, ERROR_CODES),
    "market_action": lambda value: _choice(value, {
        "a_quote", "a_daily", "a_valuation", "a_minute", "a_money_flow",
        "a_dividend", "a_events", "a_sectors",
        "btc_spot", "btc_spot_1m", "btc_ticker", "btc_derivatives",
        "a_income", "a_balance", "a_cash",
        "a_income_quarterly", "a_balance_quarterly", "a_cash_quarterly",
        "a_notices", "a_baostock_daily", "a_dragon_tiger", "a_stock_news",
    }),
    "market_endpoint": lambda value: _choice(value, {"candles", "history-candles", "ticker"}),
    "market_quality": lambda value: _choice(value, {"returned", "no_quote", "gap", "old", "last_good", "failure", "standby", "partial"}),
    "market_source": lambda value: _choice(value, {
        "HiThink Financial-API", "Galaxy AmazingData", "BaoStock",
        "Tencent Quote", "Sina Finance", "Eastmoney", "OKX_PUBLIC",
    }),
    "market_switch_reason": lambda value: _choice(value, {
        "HITHINK_UNAVAILABLE", "HITHINK_RATE_LIMIT", "HITHINK_NOT_CONFIGURED",
    }),
}
ALLOWED = {
    ("http", "request"): ("request_id", "run_id", "job_id", "route", "method", "status", "duration_ms",
                          "error_code", "market_action", "market_endpoint", "market_quality",
                           "market_source", "market_switch_reason"),
    ("worker", "claimed"): ("run_id", "job_id", "job_status", "attempt"),
    ("worker", "reclaimed"): ("run_id", "job_id", "job_status", "attempt"),
    ("worker", "finished"): ("run_id", "job_id", "job_status", "attempt", "duration_ms", "error_code"),
    ("worker", "interrupted"): ("run_id", "job_id", "job_status", "attempt", "duration_ms"),
    ("worker", "iteration_failed"): ("error_code",),
}
WARN = "[BeyondPrice] operational logs temporarily unavailable or at capacity; research continues.\n"


def _local_kind(info, kind) -> bool:
    return kind(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _utc_now():
    return datetime.now(timezone.utc)


class OperationalLogs:
    """One file-writer thread per local service. No user data or durable audit claims.

    Producers do not wait for disk. Drop-on-full/failure and best-effort shutdown are
    intentional; SQLite report/evidence/job records remain the source of truth.
    """

    def __init__(self, base: Path, *, clock=_utc_now, segment_bytes=1024 * 1024,
                 segments=4, keep_days=7, queue_size=512, console=False):
        if not (_is_int(segments, 1, 50) and _is_int(keep_days, 1, 30)
                and _is_int(segment_bytes, MAX_LINE_BYTES, 10 * 1024 * 1024)
                and _is_int(queue_size, 1, 8192)):
            raise ValueError("invalid operational log limits")
        self.base = Path(base)
        self.root = self.base / OP_ROOT
        self.clock = clock
        self.segment_bytes, self.segments, self.keep_days = segment_bytes, segments, keep_days
        self.max_files = len(MODULES) * segments * keep_days
        self.queue = Queue(maxsize=queue_size)
        self.stopping = Event()
        self.queue_full = Event()
        self.warned = False
        self.console = console
        self.last_day = None
        self.files = 0
        self.writer = Thread(target=self._run, name="beyondprice-operational-log", daemon=True)
        self.writer.start()

    def emit(self, module: str, event: str, **fields) -> bool:
        """Queue a projected event; no caller strings survive except fixed enums/IDs."""
        try:
            allowed = ALLOWED.get((module, event))
            if allowed is None or self.stopping.is_set():
                return False
            now = self.clock().astimezone(timezone.utc)
            level = ("error" if event == "iteration_failed" or fields.get("job_status") == "failed"
                     or (_is_int(fields.get("status"), 500, 599)) else
                     "warning" if _is_int(fields.get("status"), 400, 499) or event == "interrupted" else "info")
            row = {"schema_version": SCHEMA_VERSION, "timestamp": now.isoformat(timespec="milliseconds"),
                   "level": level, "module": module, "event": event}
            row.update({field: fields[field] for field in allowed if field in fields and FIELDS[field](fields[field])})
            self.queue.put_nowait((now.date(), module, row))
            return True
        except Full:
            self.queue_full.set()
            return False
        except Exception:
            return False

    def close(self, timeout=1.0):
        self.stopping.set()
        self.writer.join(timeout)

    def _run(self):
        while not self.stopping.is_set() or not self.queue.empty():
            try:
                day, module, row = self.queue.get(timeout=0.1)
            except Empty:
                continue
            try:
                if self.queue_full.is_set():
                    self._warn()
                if not self._store(day, module, row):
                    self._warn()
            except Exception:
                self._warn()
            finally:
                if self.console and (module == "worker" or row["level"] in ("warning", "error")
                                     or row.get("duration_ms", 0) >= 1500):
                    try:
                        print(json.dumps(row, separators=(",", ":"), ensure_ascii=True, allow_nan=False),
                              file=sys.stderr, flush=True)
                    except (OSError, AttributeError, ValueError):
                        pass
                self.queue.task_done()

    def _warn(self):
        if not self.warned:
            self.warned = True
            try:
                sys.stderr.write(WARN)
            except (OSError, AttributeError, ValueError):
                pass

    def _store(self, day, module, row):
        line = json.dumps(row, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii") + b"\n"
        if len(line) > MAX_LINE_BYTES:
            return False
        self.base.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._directory(self.base)
        self.root.mkdir(exist_ok=True, mode=0o700)
        self._directory(self.root)
        current = self.clock().astimezone(timezone.utc).date()
        if day < current - timedelta(days=self.keep_days-1) or day > current:
            return False
        if self.last_day != current:
            self.files = self._prune(current)
            self.last_day = current
        folder = self.root / day.isoformat()
        folder.mkdir(exist_ok=True, mode=0o700)
        self._directory(folder)

        for i in range(self.segments):
            path = folder / f"{module}.{i:02d}.jsonl"
            try:
                info = path.lstat()
            except FileNotFoundError:
                if self.files >= self.max_files:
                    return False
                flags = os.O_APPEND | os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0)
                fd = os.open(path, flags, 0o600)
                self.files += 1
            else:
                if (not self._regular(info) or info.st_size + len(line) > self.segment_bytes
                        or (info.st_size and not self._owned(path, day, module))):
                    continue
                flags = os.O_APPEND | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
                fd = os.open(path, flags)
            try:
                checked = os.fstat(fd)
                if not self._regular(checked) or checked.st_size + len(line) > self.segment_bytes:
                    continue
                if checked.st_size:
                    os.lseek(fd, -1, os.SEEK_END)
                    if os.read(fd, 1) != b"\n":
                        continue  # Never append to or erase an incomplete line.
                return os.write(fd, line) == len(line)
            finally:
                os.close(fd)
        return False

    @staticmethod
    def _directory(path):
        if not _local_kind(path.lstat(), stat.S_ISDIR):
            raise OSError("unexpected operational log directory")

    @staticmethod
    def _regular(info):
        return _local_kind(info, stat.S_ISREG) and info.st_nlink == 1

    def _owned(self, item, day, module):
        try:
            if not self._regular(item.lstat()):
                return False
            with item.open("rb") as stream:
                row = json.loads(stream.readline(MAX_LINE_BYTES))
            return (type(row) is dict and row.get("schema_version") == SCHEMA_VERSION
                    and row.get("module") == module and _choice(row.get("event"), EVENTS[module])
                    and type(row.get("timestamp")) is str and row["timestamp"].startswith(day.isoformat()+"T"))
        except (OSError, TypeError, ValueError):
            return False

    def _prune(self, current):
        oldest = current - timedelta(days=self.keep_days-1)
        count = 0
        for folder in self.root.iterdir():
            if not DAY_PATTERN.fullmatch(folder.name) or not _local_kind(folder.lstat(), stat.S_ISDIR):
                continue
            try:
                day = date.fromisoformat(folder.name)
            except ValueError:
                continue
            for item in folder.iterdir():
                match = FILE_PATTERN.fullmatch(item.name)
                if not match or not self._regular(item.lstat()):
                    continue
                if day < oldest and self._owned(item, day, match[1]):
                    item.unlink()
                else:
                    count += 1
            if day < oldest:
                try:
                    folder.rmdir()  # Never recursive; unknown files keep the directory in place.
                except OSError:
                    pass
        return count
