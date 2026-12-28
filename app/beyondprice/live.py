"""Opt-in connections, with public prices and private accounts kept separate."""
from collections import OrderedDict
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock, RLock
from time import monotonic
from uuid import uuid4

from .credential_vault import CredentialVault, VaultError
from .data.ashare_failover import AShareStandby
from .data.ashare_public import ASharePublicFallback, PublicAShareError, source_order as ashare_source_order
from .data.ashare_research import ASharePublicResearch, PublicResearchError, STANDALONE_ACTIONS as RESEARCH_ACTIONS
from .data.baostock_daily import BaoStockDailyError, read_daily
from .data.exchange_calendar import coverage as exchange_coverage
from .data.index_quotes import index_daily, index_snapshot
from .data.hithink_live import COMPANY_ACTIONS, HiThinkClient, HiThinkError
from .data.okx_derivatives import OkxDerivativesClient
from .data.okx_public import OKXPublicMarket, OKXPublicError
from .data.okx_account import OKXReadAccount, OKXAccountError
from .data.ttl_cache import TTLCache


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


def _account_key(path, *, allow_demo=True):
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
        if not allow_demo and fields["simulated"] is not False:
            return None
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


_FALLBACK_MAX = 64
_FALLBACK_AGES = {"a_quote": 30 * 60, "a_daily": 3 * 86400, "btc_spot": 4 * 3600}
_TRANSIENT = {
    "a_quote": frozenset({"HITHINK_RATE_LIMIT", "HITHINK_UNAVAILABLE"}),
    "a_daily": frozenset({"HITHINK_RATE_LIMIT", "HITHINK_UNAVAILABLE"}),
    "btc_spot": frozenset({"LIVE_PROVIDER_LIMITED", "LIVE_PROVIDER_UNAVAILABLE"}),
}


def _market_scope(action, symbol):
    if action == "btc_spot":
        return ("OKX_PUBLIC", "btc_spot", "OKX", "BTC-USDT", "SPOT", "1H", "USDT")
    if not isinstance(symbol, str) or not re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", symbol):
        raise LiveError("HITHINK_INVALID_SCOPE")
    venue = "XSHG" if symbol.endswith(".SH") else "XSHE"
    return ("HiThink Financial-API", action, venue, symbol, "CN_A",
            "1d" if action == "a_daily" else "quote", "CNY")


def _same_scope(key, record):
    source, action, venue, symbol, product, interval, currency = key
    if (record.get("synthetic") is not False or record.get("source") != source
            or record.get("venue") != venue or record.get("currency") != currency):
        return False
    if action == "btc_spot":
        return (record.get("instrument") == symbol and record.get("product") == product
                and record.get("interval") == interval)
    return (record.get("instrument_id") == symbol and record.get("market") == product
            and record.get("kind") == ("daily" if action == "a_daily" else "quote")
            and (action != "a_daily" or (record.get("interval") == interval
                                        and record.get("adjust") == "none")))


class _LastGood:
    """Short-lived same-provider fallback, measured from the original receipt."""
    def __init__(self, *, clock=monotonic, utc_now=lambda: datetime.now(timezone.utc)):
        self._clock, self._utc_now = clock, utc_now
        self._items = OrderedDict()
        self._lock = Lock()

    def forget(self, key):
        with self._lock:
            self._items.pop(key, None)

    def remember(self, key, record):
        action = key[1]
        if (record.get("stale") is True or record.get("freshness") == "stale"
                or (action == "a_quote" and (record.get("quote_state") != "reported"
                                               or record.get("last_price") is None))
                or (action == "a_daily" and not record.get("items"))
                or (action == "btc_spot" and not record.get("bars"))):
            self.forget(key)
            return
        stamp = record.get("retrieved_at" if action == "btc_spot" else "received_at")
        try:
            received = datetime.fromisoformat(stamp)
            prior_age = (self._utc_now() - received).total_seconds()
        except (TypeError, ValueError, OverflowError):
            self.forget(key)
            return
        if not 0 <= prior_age < _FALLBACK_AGES[action]:
            self.forget(key)
            return
        with self._lock:
            # A provider's own in-process cache can return an identical receipt.
            # Never move the expiry forward on a replay, nor replace newer data
            # with an out-of-order completion.
            current = self._items.get(key)
            if current and current[0] >= received:
                return
            self._items[key] = received, self._clock() - prior_age, deepcopy(record)
            self._items.move_to_end(key)
            while len(self._items) > _FALLBACK_MAX:
                self._items.popitem(last=False)

    def fallback(self, key, reason):
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            received, start, record = entry
            age = max(self._clock() - start, (self._utc_now() - received).total_seconds())
            if age < 0 or age >= _FALLBACK_AGES[key[1]]:
                self._items.pop(key, None)
                return None
            return {**deepcopy(record), "freshness": "stale", "stale": True,
                    "fallback_reason": reason, "fallback_age_seconds": int(age),
                    "fallback_source": "last_good_memory"}


def _with_exchange_coverage(daily):
    # This reference does not replace bars, backfill prices, or infer a suspension.
    return {**daily, "calendar_coverage": exchange_coverage(daily["venue"], daily.get("items"))}


class LiveSources:
    def __init__(self, parent, *, allow_demo=True):
        self._allow_demo = allow_demo
        self._baostock_path = os.getenv("BP_BAOSTOCK_DAILY_FILE")
        self._galaxy_dir = os.getenv("BP_GALAXY_QUOTE_DIR")
        self._public_ashare_approved = os.getenv("BP_ENABLE_PUBLIC_ASHARE_STANDBY") == "1"
        self._set_public_source(self._public_ashare_approved)
        self.hithink = _market_key(os.getenv("BP_HITHINK_KEY_FILE"))
        self.okx = OKXPublicMarket() if os.getenv("BP_ENABLE_OKX_PUBLIC") == "1" else None
        self.account = _account_key(os.getenv("BP_OKX_READ_KEY_FILE"), allow_demo=allow_demo)
        self.tape = (MarketTape(parent / "market.sqlite3")
                     if os.getenv("BP_LIVE_MARKET_RETENTION_APPROVED") == "1" else None)
        self._okx_derivatives = OkxDerivativesClient()
        self._account_lock, self._account_next = Lock(), 0
        self._last_good = _LastGood()
        self._config_lock, self._config_revision = RLock(), 0
        self._market_revision = 0
        self._managed = {
            "hithink": self.hithink,
            "okx_public": self.okx,
            "okx_read": self.account,
            "public_ashare": True if self._public_ashare_approved else None,
        }
        self._session_override = set()
        self._okx_accounts = {}
        self._default_account_version = uuid4().hex
        self._vault = CredentialVault(parent)
        self._saved_sources = set()
        self._vault_accounts = set()
        self._vault_unavailable_accounts = 0
        if self._vault.state == "ready":
            try:
                with closing(self._vault.connect()) as db:
                    db.execute("CREATE TABLE IF NOT EXISTS vault_live_sources (name TEXT PRIMARY KEY, sealed BLOB NOT NULL)")
                    for name, sealed in db.execute("SELECT name,sealed FROM vault_live_sources"):
                        secret = self._vault.unseal(("live", name), sealed)
                        if name == "hithink":
                            self.hithink = HiThinkClient(secret["key"])
                        elif name == "okx_read" and secret["simulated"] is False:
                            self.account = OKXReadAccount(**secret)
                        else:
                            raise VaultError("invalid source")
                        self._saved_sources.add(name)
                    stored = db.execute("SELECT id,label,region,version,sealed FROM vault_okx_accounts ORDER BY rowid LIMIT 10").fetchall()
                for key, label, region, version, sealed in stored:
                    if not all(isinstance(v, str) and re.fullmatch(r"[a-f0-9]{32}", v) for v in (key, version)):
                        self._vault_unavailable_accounts += 1
                        continue
                    try:
                        secrets = self._vault.unseal(("okx", key, region, version), sealed)
                        client = OKXReadAccount(region=region, **secrets)
                    except (VaultError, OKXAccountError, TypeError, ValueError):
                        self._vault_unavailable_accounts += 1
                        continue
                    self._okx_accounts[key] = (label, region, client, version)
                    self._vault_accounts.add(key)
            except (sqlite3.Error, VaultError, KeyError, TypeError, ValueError, HiThinkError, OKXAccountError):
                self._saved_sources.clear()
                self.hithink = self._managed["hithink"]
                self.account = self._managed["okx_read"]
                self._vault.state = "locked"

    def status(self):
        with self._config_lock:
            return {"hithink_market": self.hithink is not None, "hithink_broker": False,
                    "okx_public": self.okx is not None, "okx_read_account": self.account is not None,
                    "market_capture": self.tape is not None,
                    "galaxy_quote_standby_configured": bool(self._galaxy_dir and Path(self._galaxy_dir).is_dir()),
                    "baostock_daily": bool(self._baostock_path and Path(self._baostock_path).is_file()),
                    "public_ashare_standby": self._public_ashare is not None,
                    "public_ashare_approved": self._public_ashare_approved}

    def _set_public_source(self, enabled):
        # A late response can only populate its own discarded generation.
        self._public_cache = TTLCache()
        self._public_ashare = ASharePublicFallback(cache=self._public_cache) if enabled else None
        self._public_research = ASharePublicResearch(cache=self._public_cache) if enabled else None
        self._ashare_standby = AShareStandby(
            galaxy_dir=self._galaxy_dir, baostock_path=self._baostock_path,
            public_fallback=self._public_ashare,
        )

    def studio_reads(self, symbol):
        """Only explicit, uncredentialed public data. Abort a batch on any settings change."""
        with self._config_lock:
            revision, reader = self._config_revision, self._public_research
            if reader is None:
                raise LiveError("PUBLIC_ASHARE_NOT_ENABLED")
        results = {}
        for action in ("income", "balance", "cashflow", "a_valuation", "a_notices"):
            with self._config_lock:
                self._check_revision(revision)
            try:
                results[action] = (reader.query(action, symbol) if action.startswith("a_")
                                   else reader.studio_statement(symbol, action))
            except PublicResearchError as exc:
                if exc.code == "PUBLIC_ASHARE_RATE_LIMIT":
                    break
        with self._config_lock:
            self._check_revision(revision)
        return revision, results

    def check_studio_source(self, revision):
        with self._config_lock:
            self._check_revision(revision)
            if self._public_research is None:
                raise LiveError("PUBLIC_ASHARE_NOT_ENABLED")

    def factor_history(self, symbol):
        """Explicit 240-day public read. No implicit fallback or private data."""
        with self._config_lock:
            revision, provider = self._config_revision, self._public_ashare
        if provider is None:
            raise LiveError("PUBLIC_ASHARE_NOT_ENABLED")
        try:
            result = provider.daily(symbol, window_days=240)
        except PublicAShareError as exc:
            raise LiveError(exc.code) from None
        with self._config_lock:
            self._check_revision(revision)
            return result

    def accounts(self):
        with self._config_lock:
            items = [{"id": key, "label": value[0], "region": value[1], "managed": False, "version": value[3],
                      "storage": "vault" if key in self._vault_accounts else "session"}
                     for key, value in self._okx_accounts.items()]
            if self.account is not None:
                items.insert(0, {"id": "default", "label": "现有只读账户",
                                 "region": None, "managed": True, "version": self._default_account_version,
                                 "storage": self.settings()["origins"]["okx_read"]})
            return {"accounts": items, "volatile": not self._vault_accounts or len(self._okx_accounts) > len(self._vault_accounts), "vault_state": self._vault.state,
                    "vault_unavailable_accounts": self._vault_unavailable_accounts}

    def configure_account(self, body):
        fields = {"add": {"label", "region", "api_key", "api_secret", "passphrase"},
                  "replace": {"id", "label", "region", "api_key", "api_secret", "passphrase"},
                  "remove": {"id"}, "rename": {"id", "label"}}
        action = body.get("action")
        if not isinstance(action, str) or action not in fields:
            raise LiveError("LIVE_SETTINGS_INVALID")
        required = {"action"} | fields[action]
        if set(body) != required and (action not in ("add", "replace") or set(body) != required | {"storage"}):
            raise LiveError("LIVE_SETTINGS_INVALID")
        storage = body.get("storage", "vault" if action == "add" else "session")
        if storage not in ("session", "vault") or (storage == "vault" and self._vault.state != "ready"):
            raise LiveError("LIVE_SETTINGS_INVALID")
        key = body.get("id")
        label = body.get("label")
        if action != "remove":
            if not isinstance(label, str) or not (1 <= len(label.strip()) <= 40) or not label.isprintable():
                raise LiveError("LIVE_SETTINGS_INVALID")
            label = label.strip()
        try:
            client = (OKXReadAccount(**{k: body[k] for k in ("region", "api_key", "api_secret", "passphrase")})
                      if action in ("add", "replace") else None)
        except OKXAccountError:
            raise LiveError("LIVE_SETTINGS_INVALID") from None
        with self._config_lock:
            if action == "add":
                if len(self._okx_accounts) + self._vault_unavailable_accounts >= 10:
                    raise LiveError("LIVE_SETTINGS_INVALID")
                key = uuid4().hex
            elif not isinstance(key, str) or key not in self._okx_accounts:
                raise LiveError("LIVE_SETTINGS_INVALID")
            was_saved = key in self._vault_accounts
            if action == "replace" and was_saved and "storage" not in body:
                raise LiveError("LIVE_SETTINGS_INVALID")
            version = uuid4().hex
            if was_saved or storage == "vault":
                try:
                    with closing(self._vault.connect()) as db, db:
                        if action == "rename":
                            db.execute("UPDATE vault_okx_accounts SET label=? WHERE id=?", (label, key))
                        elif action == "remove" or storage == "session":
                            db.execute("DELETE FROM vault_okx_accounts WHERE id=?", (key,))
                        else:
                            secret = {k: body[k] for k in ("api_key", "api_secret", "passphrase")}
                            sealed = self._vault.seal(("okx", key, body["region"], version), secret)
                            db.execute("INSERT INTO vault_okx_accounts VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                                       "label=excluded.label,region=excluded.region,version=excluded.version,sealed=excluded.sealed",
                                       (key, label, body["region"], version, sealed))
                except (sqlite3.Error, VaultError):
                    raise LiveError("LIVE_SETTINGS_INVALID") from None
            if action == "remove":
                del self._okx_accounts[key]
                self._vault_accounts.discard(key)
            elif action == "rename":
                _, region, old, old_version = self._okx_accounts[key]
                self._okx_accounts[key] = (label, region, old, old_version)
            else:
                self._okx_accounts[key] = (label, body["region"], client, version)
                if storage == "vault":
                    self._vault_accounts.add(key)
                else:
                    self._vault_accounts.discard(key)
            self._config_revision += 1
            return self.accounts()

    def settings(self):
        with self._config_lock:
            return {**self.status(), "public_ashare_order": ashare_source_order(),
                    "public_ashare_health": self._public_ashare.health() if self._public_ashare else {},
                    "cache_stats": {"public_market": self._public_cache.stats()},
                    "volatile": bool(self._session_override), "vault_state": self._vault.state,
                    "origins": {name: ("session" if name in self._session_override else
                                       "vault" if name in self._saved_sources else
                                       "managed" if value is not None else "none")
                                for name, value in self._managed.items()}}

    def configure(self, body):
        fields = {
            "set_hithink": {"key"},
            "set_okx_read": {"region", "api_key", "api_secret", "passphrase", "simulated"},
            "set_okx_public": {"enabled"},
            "set_public_ashare": {"enabled"},
            "reset_hithink": set(), "reset_okx_read": set(), "reset_okx_public": set(),
            "reset_public_ashare": set(),
        }
        action = body.get("action")
        storage = "session"
        if action in ("set_hithink", "set_okx_read"):
            body = dict(body)
            storage = body.pop("storage", "vault")
            if storage not in ("vault", "session") or (storage == "vault" and body.get("simulated")):
                raise LiveError("LIVE_SETTINGS_INVALID")
        if not isinstance(action, str) or action not in fields or set(body) != {"action"} | fields[action]:
            raise LiveError("LIVE_SETTINGS_INVALID")
        parts = {
            "hithink": "hithink",
            "okx_read": "account",
            "okx_public": "okx",
            "public_ashare": "_public_ashare",
        }
        operation, name = action.split("_", 1)
        try:
            if operation == "reset":
                new = self._managed[name]
            elif name == "hithink":
                new = HiThinkClient(body["key"])
            elif name == "okx_read":
                if not self._allow_demo and body["simulated"] is not False:
                    raise LiveError("LIVE_SETTINGS_INVALID")
                new = OKXReadAccount(**{key: body[key] for key in fields[action]})
            elif name == "okx_public" and type(body["enabled"]) is bool:
                new = OKXPublicMarket() if body["enabled"] else None
            elif name == "public_ashare" and type(body["enabled"]) is bool:
                if body["enabled"] and not self._public_ashare_approved:
                    raise LiveError("LIVE_SETTINGS_INVALID")
                new = body["enabled"]
            else:
                raise LiveError("LIVE_SETTINGS_INVALID")
        except (HiThinkError, OKXAccountError, ValueError, TypeError):
            raise LiveError("LIVE_SETTINGS_INVALID") from None
        with self._config_lock:
            if operation == "reset" and name in ("hithink", "okx_read") and self._vault.state == "locked":
                raise LiveError("LIVE_SETTINGS_INVALID")
            if storage == "vault" or (operation == "reset" and name in self._saved_sources):
                if self._vault.state != "ready":
                    raise LiveError("LIVE_SETTINGS_INVALID")
                try:
                    with closing(self._vault.connect()) as db, db:
                        if operation == "reset":
                            db.execute("DELETE FROM vault_live_sources WHERE name=?", (name,))
                        else:
                            secret = {k: body[k] for k in fields[action]}
                            sealed = self._vault.seal(("live", name), secret)
                            if self._vault.unseal(("live", name), sealed) != secret:
                                raise VaultError("verification failed")
                            db.execute("INSERT OR REPLACE INTO vault_live_sources VALUES (?,?)", (name, sealed))
                except (VaultError, sqlite3.Error):
                    raise LiveError("LIVE_SETTINGS_INVALID") from None
                if operation == "reset":
                    self._saved_sources.discard(name)
                else:
                    self._saved_sources.add(name)
            if name == "public_ashare":
                self._set_public_source(bool(new))
            else:
                setattr(self, parts[name], new)
                if name == "hithink":
                    self._set_public_source(self._public_ashare is not None)
            if name=="okx_public":self._okx_derivatives=OkxDerivativesClient()
            if name == "okx_read":
                self._default_account_version = uuid4().hex
            if operation == "reset" or storage == "vault":
                self._session_override.discard(name)
            else:
                self._session_override.add(name)
            self._config_revision += 1
            if name in {'hithink', 'okx_public', 'public_ashare'}:
                self._market_revision += 1
            self._last_good = _LastGood()
            return self.settings()

    def _check_revision(self, revision):
        if self._config_revision != revision:
            raise LiveError("LIVE_SETTINGS_CHANGED")

    def search_stocks(self, keyword):
        return self._ticker_metadata(keyword, labels=False)

    def index_quotes(self, symbol):
        with self._config_lock:
            revision, provider, standby = self._config_revision, self.hithink, self._ashare_standby
        if not provider:
            alternate = standby.read_index(symbol, "HITHINK_NOT_CONFIGURED")
            if alternate is not None:
                with self._config_lock:
                    self._check_revision(revision)
                return alternate
            raise LiveError("HITHINK_NOT_CONFIGURED")
        try:
            result = index_snapshot(provider) if symbol is None else index_daily(provider, symbol)
        except HiThinkError as exc:
            if exc.code in {"HITHINK_RATE_LIMIT", "HITHINK_UNAVAILABLE"}:
                alternate = standby.read_index(symbol, exc.code)
                if alternate is not None:
                    with self._config_lock:
                        self._check_revision(revision)
                    return alternate
            raise
        with self._config_lock:
            self._check_revision(revision)
        return result

    def ticker_labels(self, symbols):
        return self._ticker_metadata(symbols, labels=True)

    def _ticker_metadata(self, value, *, labels):
        with self._config_lock:
            revision, provider = self._config_revision, self.hithink
        if not provider:
            raise LiveError("HITHINK_NOT_CONFIGURED")
        result = provider.ticker_labels(value) if labels else provider.search_stocks(value)
        with self._config_lock:
            self._check_revision(revision)
        return result

    def filing_detail(self, symbol, notice):
        with self._config_lock:
            revision, provider = self._config_revision, self.hithink
        if not provider:
            raise LiveError("HITHINK_NOT_CONFIGURED")
        result = provider.filing_detail(symbol, notice)
        with self._config_lock:
            self._check_revision(revision)
        return result

    def query(self, action, symbol=None, *, account_id=None, expected_version=None, record_market=True):
        with self._config_lock:
            revision = self._config_revision
            hithink, okx, account, fallback = self.hithink, self.okx, self.account, self._last_good
            derivatives = self._okx_derivatives
            standby = self._ashare_standby
            public_ashare_enabled = self._public_ashare is not None
            public_research = self._public_research
            account_version = self._default_account_version
            if action == "okx_balance" and account_id not in (None, "default"):
                selected = self._okx_accounts.get(account_id) if isinstance(account_id, str) else None
                account = selected[2] if selected else None
                account_version = selected[3] if selected else None
        if action == "okx_balance":
            if not account or (expected_version is not None and expected_version != account_version):
                raise LiveError("OKX_READ_NOT_CONFIGURED")
            with self._account_lock:
                if monotonic() < self._account_next:
                    raise LiveError("LIVE_PROVIDER_LIMITED")
                self._account_next = monotonic()+5
            balances = account.balances()
            with self._config_lock:
                self._check_revision(revision)
                return {**balances, "account_id": account_id, "account_version": account_version} if account_id is not None else balances
        if action == "btc_spot_1m":
            if not okx:
                raise LiveError("OKX_PUBLIC_NOT_ENABLED")
            if symbol is not None:
                raise LiveError("LIVE_INVALID_ACTION")
            record = okx.spot_1m()
            with self._config_lock:
                self._check_revision(revision)
                return record  # Opt-in snapshot only; never captured or used as last-good 1H.
        if action == "btc_ticker":
            if not okx:
                raise LiveError("OKX_PUBLIC_NOT_ENABLED")
            if symbol is not None:
                raise LiveError("LIVE_INVALID_ACTION")
            result = okx.spot_ticker()
            with self._config_lock:
                self._check_revision(revision)
                return result
        if action == "btc_derivatives":
            if not okx:
                raise LiveError("OKX_PUBLIC_NOT_ENABLED")
            if symbol is not None:
                raise LiveError("LIVE_INVALID_ACTION")
            report = derivatives.snapshot()
            with self._config_lock:
                self._check_revision(revision)
                return report  # Independent observation, never a spot fallback or market tape.
        if action == "a_baostock_daily":
            return _with_exchange_coverage(read_daily(self._baostock_path, symbol))
        if action in RESEARCH_ACTIONS:
            if public_research is None:
                raise LiveError("PUBLIC_ASHARE_NOT_ENABLED")
            if action == "a_sectors":
                if symbol is not None:
                    raise LiveError("LIVE_INVALID_ACTION")
            elif not isinstance(symbol, str) or not re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", symbol):
                raise LiveError("HITHINK_INVALID_SCOPE")
            try:
                result = public_research.query(action, None if action == "a_sectors" else symbol)
            except PublicResearchError as exc:
                raise LiveError(exc.code) from None
            with self._config_lock:
                self._check_revision(revision)
            return result
        if action in COMPANY_ACTIONS:
            if not isinstance(symbol, str) or not re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", symbol):
                raise LiveError("HITHINK_INVALID_SCOPE")
            fallback_reason = None
            if not hithink:
                fallback_reason = "HITHINK_NOT_CONFIGURED"
            else:
                try:
                    candidate = hithink.company(action, symbol)
                    with self._config_lock:
                        self._check_revision(revision)
                    return candidate  # No quote fallback/capture for company disclosures.
                except HiThinkError as exc:
                    if exc.code in {"HITHINK_RATE_LIMIT", "HITHINK_UNAVAILABLE"} and public_research is not None:
                        fallback_reason = exc.code
                    else:
                        raise
            if fallback_reason and public_research is not None and action != "a_stock_news":
                try:
                    alt = public_research.query(action, symbol)
                    with self._config_lock:
                        self._check_revision(revision)
                    return {**alt, "fallback_source": "provider_failover", "fallback_reason": fallback_reason}
                except PublicResearchError:
                    pass
            raise LiveError(fallback_reason or "HITHINK_UNAVAILABLE")
        if action not in _FALLBACK_AGES:
            raise LiveError("LIVE_INVALID_ACTION")
        key = _market_scope(action, symbol)
        try:
            if action == "btc_spot":
                if not okx:
                    raise LiveError("OKX_PUBLIC_NOT_ENABLED")
                record = okx.spot_1h()
            else:
                if not hithink:
                    raise LiveError("HITHINK_NOT_CONFIGURED")
                record = hithink.quote(symbol) if action == "a_quote" else hithink.daily(symbol)
        except (HiThinkError, OKXPublicError, LiveError) as exc:
            # Do not rotate on suspended/no-quote, market scope, credential,
            # rejected requests, or bad schema. Independent opt-in evidence is
            # tried before an old primary result. Never tape a standby payload.
            allow_standby = (
                action in {"a_quote", "a_daily"}
                and (exc.code in _TRANSIENT[action]
                     or (exc.code == "HITHINK_NOT_CONFIGURED" and public_ashare_enabled))
            )
            if allow_standby:
                alternate = standby.read(action, symbol, key[2], exc.code)
                if alternate is not None:
                    with self._config_lock:
                        self._check_revision(revision)
                        return _with_exchange_coverage(alternate) if action == "a_daily" else alternate
            with self._config_lock:
                self._check_revision(revision)
                if exc.code in _TRANSIENT[action]:
                    previous = fallback.fallback(key, exc.code)
                    if previous is not None:
                        return _with_exchange_coverage(previous) if action == "a_daily" else previous
                else:
                    fallback.forget(key)
            raise
        with self._config_lock:
            self._check_revision(revision)
            if not isinstance(record, dict) or not _same_scope(key, record):
                fallback.forget(key)
                raise LiveError("LIVE_PROVIDER_INVALID" if action == "btc_spot" else "HITHINK_BAD_RESPONSE")
            fallback.remember(key, record)
            if action == "a_daily":
                record = _with_exchange_coverage(record)
            if self.tape and record_market:
                try:
                    return {**record, "capture_id": self.tape.capture(action, record)}
                except (ValueError, KeyError, sqlite3.Error):
                    return {**record, "capture_unavailable": True}
            return record
