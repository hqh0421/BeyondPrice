"""Opt-in connections, with public prices and private accounts kept separate."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import monotonic

from .data.hithink_live import HiThinkClient, HiThinkError
from .data.okx_public import OKXPublicMarket, OKXPublicError
from .data.okx_account import OKXReadAccount, OKXAccountError


class LiveError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _market_key(path):
    if not path:
        return None
    try:
        with Path(path).open("rb") as file:
            raw = file.read(4097)
        if len(raw) > 4096:
            raise ValueError
        active = [line.strip() for line in raw.decode("utf-8-sig").splitlines()
                  if line.strip() and not line.lstrip().startswith("#")]
        # A mounted file must contain this one credential and no unrelated secrets.
        if len(active) != 1:
            raise ValueError
        match = re.fullmatch(r"HITHINK_FINANCE_API_KEY\s*=\s*(\S+)", active[0])
        if not match:
            raise ValueError
        key = match[1]
        if len(key) > 2 and key[0] == key[-1] and key[0] in {"'", '"'}:
            key = key[1:-1]
        return HiThinkClient(key)
    except (OSError, UnicodeError, ValueError, HiThinkError):
        return None


def _account_key(path):
    if not path:
        return None

    def only_unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError
        return result

    try:
        with Path(path).open("rb") as file:
            raw = file.read(4097)
        if len(raw) > 4096:
            raise ValueError
        fields = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=only_unique)
        if type(fields) is not dict or set(fields) != {"region", "api_key", "api_secret", "passphrase", "simulated"}:
            raise ValueError
        return OKXReadAccount(**fields)
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError, OKXAccountError):
        return None


class MarketTape:
    """Opt-in bounded capture, not counsel on the provider's retention rights."""
    def __init__(self, path):
        self.path = Path(path)
        with self._connection() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS market_batches_v1 (
                digest TEXT PRIMARY KEY, source TEXT NOT NULL, scope TEXT NOT NULL,
                received_at TEXT NOT NULL, payload TEXT NOT NULL
            )""")
            con.execute("""CREATE INDEX IF NOT EXISTS market_batches_scope_v1
                ON market_batches_v1(source,scope,received_at)""")

    def _connection(self):
        return _ClosingSQLite(self.path)

    def capture(self, action, record):
        if action not in {"a_quote", "a_daily", "btc_spot"} or record.get("synthetic") is not False:
            raise ValueError("not a market capture")
        source = record["source"]
        iid = record.get("instrument_id") or record.get("instrument")
        stamp = record.get("received_at") or record.get("retrieved_at")
        if not all(isinstance(x, str) and x for x in (source, iid, stamp)):
            raise ValueError("missing provenance")
        scope = f"{action}:{record.get('venue','')}:{iid}:{record.get('interval','')}"
        payload = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        key = sha256(payload.encode("utf-8")).hexdigest()
        with self._connection() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("INSERT OR IGNORE INTO market_batches_v1 VALUES (?,?,?,?,?)",
                        (key, source, scope, stamp, payload))
            con.execute("""DELETE FROM market_batches_v1 WHERE digest IN
                (SELECT digest FROM market_batches_v1 ORDER BY received_at DESC,digest DESC LIMIT -1 OFFSET 250)""")
        return key


class _ClosingSQLite:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.conn = sqlite3.connect(self.path, timeout=3)
        return self.conn

    def __exit__(self, typ, val, trace):
        try:
            self.conn.rollback() if typ else self.conn.commit()
        finally:
            self.conn.close()


class LiveSources:
    def __init__(self, parent):
        self.hithink = _market_key(os.getenv("BP_HITHINK_KEY_FILE"))
        self.okx = OKXPublicMarket() if os.getenv("BP_ENABLE_OKX_PUBLIC") == "1" else None
        self.account = _account_key(os.getenv("BP_OKX_READ_KEY_FILE"))
        self.tape = (MarketTape(parent / "market.sqlite3")
                     if os.getenv("BP_LIVE_MARKET_RETENTION_APPROVED") == "1" else None)
        self._account_lock, self._account_next = Lock(), 0

    def status(self):
        return {"hithink_market": self.hithink is not None, "hithink_broker": False,
                "okx_public": self.okx is not None, "okx_read_account": self.account is not None,
                "market_capture": self.tape is not None}

    def query(self, action, symbol=None):
        if action in {"a_quote", "a_daily"}:
            if not self.hithink:
                raise LiveError("HITHINK_NOT_CONFIGURED")
            record = (self.hithink.quote(symbol) if action == "a_quote" else self.hithink.daily(symbol))
        elif action == "btc_spot":
            if not self.okx:
                raise LiveError("OKX_PUBLIC_NOT_ENABLED")
            record = self.okx.spot_1h()
        elif action == "okx_balance":
            if not self.account:
                raise LiveError("OKX_READ_NOT_CONFIGURED")
            with self._account_lock:
                if monotonic() < self._account_next:
                    raise LiveError("LIVE_PROVIDER_LIMITED")
                self._account_next = monotonic()+5
            return self.account.balances()
        else:
            raise LiveError("LIVE_INVALID_ACTION")
        if self.tape:
            try:
                return {**record, "capture_id": self.tape.capture(action, record)}
            except (ValueError, KeyError, sqlite3.Error):
                return {**record, "capture_unavailable": True}
        return record
