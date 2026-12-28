"""Single-owner watch quotes: bounded serial acquisition, local cache reads only.

The scheduler uses existing authorized public source contracts, never the HTTP
query route (and therefore never dispatches a market-alert observation).
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone, time as daytime
from decimal import Decimal
from threading import Event, Lock, RLock, Thread
from time import monotonic, time
from pathlib import Path
import json
import re
import sqlite3

from .data.exchange_calendar import market_day
from .workspace import STOCK

CST = timezone(timedelta(hours=8))
BTC = "BTC-USDT"
PUBLIC = {"Tencent Quote", "Sina Finance", "Eastmoney"}
PRIMARY = "HiThink Financial-API"
GALAXY = "Galaxy AmazingData"
SOURCES = PUBLIC | {PRIMARY, GALAXY, "OKX_PUBLIC"}
GAP = 5
INTERVAL = {"stock": 60, "crypto": 30}
MAX_AGE = 30 * 86400  # retention-approved last value; not a live data freshness guarantee
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,23})(?:\.[0-9]{1,18})?")
STAMP = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})")

def group(symbol):
    return "crypto" if symbol == BTC else "stock"

def enabled(symbol, status):
    return bool(status.get("okx_public")) if symbol == BTC else bool(
        status.get("hithink_market") or status.get("public_ashare_standby"))

def source_enabled(source, status):
    if source == PRIMARY:
        return bool(status.get("hithink_market"))
    if source in PUBLIC:
        return bool(status.get("public_ashare_standby"))
    if source == GALAXY:
        return bool(status.get("galaxy_quote_standby_configured")) and bool(
            status.get("hithink_market") or status.get("public_ashare_standby"))
    return source == "OKX_PUBLIC" and bool(status.get("okx_public"))

def timestamp(value):
    if not isinstance(value, str) or not STAMP.fullmatch(value):
        raise ValueError("invalid timestamp")
    return datetime.fromisoformat(value).timestamp()

def price(value):
    if not isinstance(value, str) or not DECIMAL.fullmatch(value) or Decimal(value) <= 0:
        raise ValueError("invalid price")
    return value

def a_session(symbol, now):
    dt = datetime.fromtimestamp(now, CST)
    venue = "XSHG" if symbol.endswith(".SH") else "XSHE"
    status = market_day(venue, dt.date())
    if status == "unknown":
        return "unknown_calendar", dt
    if status != "scheduled_open":
        return "closed", dt
    if daytime(9, 30) <= dt.time() < daytime(11, 30) or daytime(13) <= dt.time() < daytime(15):
        return "open", dt
    if dt.time() >= daytime(15):
        return "after_close", dt
    return "break", dt

def normalize(symbol, record, now, status):
    if not isinstance(record, dict) or record.get("synthetic") is not False or record.get("stale") is True or record.get("status") in {"unavailable", "partial"}:
        return None
    source = record.get("source")
    if source not in SOURCES or not source_enabled(source, status) or record.get("freshness") == "stale" or record.get("fallback_source") == "last_good_memory":
        return None
    try:
        if symbol == BTC:
            if (source != "OKX_PUBLIC" or record.get("instrument") != symbol
                    or record.get("venue") != "OKX" or record.get("product") != "SPOT"
                    or record.get("kind") != "ticker" or record.get("currency") != "USDT"):
                return None
            currency = "USDT"
            received = record.get("retrieved_at")
            observed, kind = record.get("ticker_generated_at"), "event"
        else:
            if (source == "OKX_PUBLIC" or record.get("instrument_id") != symbol
                    or record.get("venue") != ("XSHG" if symbol.endswith(".SH") else "XSHE")
                    or record.get("market") != "CN_A" or record.get("kind") != "quote"
                    or record.get("currency") != "CNY" or record.get("quote_state") != "reported"):
                return None
            currency, received = "CNY", record.get("received_at")
            verified = record.get("freshness") == "source_timestamp_validated"
            observed, kind = (record.get("symbol_time"), "event") if verified and record.get("symbol_time") else (
                record.get("provider_batch_at"), "batch")
            if observed is None:
                kind = "received_only"
        receipt = timestamp(received)
        if not now - MAX_AGE <= receipt <= now + 15:
            return None
        if observed is not None and timestamp(observed) > min(now + 15, receipt + 15):
            return None
        if symbol == BTC and observed is None:
            return None
        return {"symbol": symbol, "price": price(record.get("last_price")),
                "currency": currency, "source": source, "source_at": observed,
                "time_kind": kind, "received_at": received}
    except (TypeError, ValueError, ArithmeticError, OverflowError):
        return None

def valid_saved(symbol, value, now):
    """Validate normalized persisted values; never deserialize provider payloads."""
    if not isinstance(value, dict) or set(value) != {"symbol", "price", "currency", "source", "source_at", "time_kind", "received_at"}:
        return False
    try:
        return (value["symbol"] == symbol and (symbol == BTC or STOCK.fullmatch(symbol))
                and value["currency"] == ("USDT" if symbol == BTC else "CNY")
                and value["source"] in SOURCES and (value["source"] == "OKX_PUBLIC") == (symbol == BTC)
                and value["time_kind"] in {"event", "batch", "received_only"}
                and (value["source_at"] is None) == (value["time_kind"] == "received_only")
                and (symbol != BTC or value["time_kind"] == "event")
                and now - MAX_AGE <= timestamp(value["received_at"]) <= now + 15
                and (value["source_at"] is None or timestamp(value["source_at"]) <= timestamp(value["received_at"]) + 15)
                and bool(price(value["price"])))
    except (TypeError, ValueError, ArithmeticError, OverflowError):
        return False

class WatchQuotes:
    def __init__(self, live, workspace, parent, *, disabled=False, clock=monotonic, wall=time, overview=None):
        self.live, self.workspace = live, workspace
        self.overview, self.overview_next = overview, True
        self.disabled, self.clock, self.wall = disabled, clock, wall
        self.lock, self.run_lock, self.stop = RLock(), Lock(), Event()
        self.thread = None
        self.values, self.due, self.failures, self.closed_attempts = {}, {}, {}, {}
        self.group_due = {"stock": 0, "crypto": 0}
        self.cursor, self.next, self.inflight = 0, 0, None
        self.market_revision = getattr(live, '_market_revision', live._config_revision)
        self.obsolete = set()
        self.file = Path(parent) / "watch_quotes.sqlite3" if live.status().get("market_capture") else None
        if self.file:
            try:
                with closing(self.connect()) as db, db:
                    invalid=[]
                    for symbol, raw in db.execute("SELECT symbol, payload FROM watch_quote"):
                        try:
                            value = json.loads(raw)
                            if valid_saved(symbol, value, self.wall()):
                                self.values[symbol] = value
                            else:
                                invalid.append((symbol,))
                        except (ValueError, TypeError):
                            invalid.append((symbol,))
                    db.executemany('DELETE FROM watch_quote WHERE symbol=?',invalid)
            except sqlite3.Error:
                self.file = None
        self.obsolete.update(self.values)  # A persisted value is a prior receipt, not a new observation.
        try:
            self.reconcile()
        except (sqlite3.Error, ValueError, OSError):
            # A damaged/temporarily unavailable workspace cannot stop the
            # whole desktop from starting; never disclose its old watch values.
            self.values.clear()

    def connect(self):
        db = sqlite3.connect(self.file, timeout=3)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS watch_quote(symbol TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            return db
        except BaseException:
            db.close()
            raise

    def scope(self):
        section = self.workspace.get()["sections"]["watch"]
        return section["revision"], list((section["value"] or {}).get("symbols", []))

    def save(self, symbol, value):
        if not self.file:
            return
        try:
            with closing(self.connect()) as db, db:
                if value is None:
                    db.execute("DELETE FROM watch_quote WHERE symbol=?", (symbol,))
                else:
                    db.execute("INSERT OR REPLACE INTO watch_quote VALUES (?,?)",
                               (symbol, json.dumps(value, separators=(",", ":"))))
        except sqlite3.Error:
            # Disk failure never prevents session-only display; do not overwrite the
            # existing file with a different database or claim persistent writes.
            self.file = None

    def prune(self, symbols, now):
        allowed = set(symbols)
        for symbol in list(self.values):
            if symbol not in allowed or not valid_saved(symbol, self.values[symbol], now):
                self.values.pop(symbol, None)
                self.obsolete.discard(symbol)
                self.save(symbol, None)
        self.obsolete.intersection_update(self.values)
        for mapping in (self.due, self.failures, self.closed_attempts):
            for symbol in list(mapping):
                if symbol not in allowed:
                    mapping.pop(symbol, None)

    def sync_generation(self, revision):
        if revision > self.market_revision:
            self.market_revision = revision
            self.obsolete.update(self.values)
            # A newly authorized source must be tried under the new config;
            # preserve the global and provider group embargo from rate limits.
            self.due.clear()
            self.failures.clear()
            self.closed_attempts.clear()

    def reconcile(self):
        _, symbols = self.scope()
        with self.lock:
            self.prune(symbols, self.wall())

    def start(self):
        if self.thread is None and not self.disabled:
            self.thread = Thread(target=self.loop, name="watch-quotes", daemon=True)
            self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(2)

    def loop(self):
        while not self.stop.is_set():
            try:
                self.cycle()
            except (sqlite3.Error, ValueError, OSError):
                pass
            self.stop.wait(1)

    def cycle(self):
        # One producer for both scopes. Alternate when both are due; use an
        # otherwise-idle slot for whichever has work. No browser fan-out.
        if self.overview and self.overview_next and self.step_overview():
            self.overview_next = False
            return True
        if self.step():
            self.overview_next = True
            return True
        if self.overview and self.step_overview():
            self.overview_next = False
            return True
        return False

    def step_overview(self):
        if self.disabled or self.stop.is_set() or not self.run_lock.acquire(blocking=False):
            return False
        try:
            _, symbols = self.scope()
            now,tick=self.wall(),self.clock()
            with self.live._config_lock:
                status,config=self.live.status(),self.live._config_revision
                revision=getattr(self.live,'_market_revision',config)
            with self.lock:
                self.sync_generation(revision)
                if tick<self.next:return False
                key=self.overview.reserve(status,revision,tick,now,BTC in symbols,self.group_due)
                if key is None:return False
                self.next=tick+GAP
            limited=self.overview.refresh(key,status,config,revision,self.stop)
            if limited:
                group='crypto' if key in {'btc','btc_derivatives'} else 'macro' if key=='macro' else 'stock'
                with self.lock:self.group_due[group]=self.clock()+60
            return True
        finally:self.run_lock.release()

    def off_hours_eligible(self, symbol, value, now):
        session, dt = a_session(symbol, now)
        if session == "unknown_calendar":
            return False, None
        if session == "open":
            return True, None
        # A single cache warmup on a known calendar day when no usable value
        # exists. A separate once-after-close refresh only on a scheduled day,
        # when the last receipt still predates close.
        day = dt.date().isoformat()
        if session == "after_close" and (value is None or datetime.fromtimestamp(timestamp(value["received_at"]), CST)
                                         < dt.replace(hour=15, minute=0, second=0, microsecond=0)):
            key = (day, "close")
        elif value is None:
            key = (day, "cold")
        else:
            return False, None
        return self.closed_attempts.get(symbol) != key, key

    def step(self):
        if self.disabled or self.stop.is_set() or not self.run_lock.acquire(blocking=False):
            return False
        chosen = None
        try:
            rev, symbols = self.scope()
            now, tick = self.wall(), self.clock()
            with self.live._config_lock:
                status, config = self.live.status(), self.live._config_revision
                market_revision = getattr(self.live, '_market_revision', config)
            with self.lock:
                self.sync_generation(market_revision)
                self.prune(symbols, now)
                if tick < self.next or not symbols:
                    return False
                if self.overview and BTC in symbols and BTC not in self.values:
                    shared=self.overview.shared_btc(status,market_revision,now)
                    if shared is not None:
                        value=normalize(BTC,shared,now,status)
                        if value:
                            self.values[BTC]=value;self.due[BTC]=tick+max(0,INTERVAL['crypto']-(now-timestamp(value['received_at'])));self.save(BTC,value)
                order = [(self.cursor + offset) % len(symbols) for offset in range(len(symbols))]
                # BTC is a separate 24-hour product. It may not wait for
                # hundreds of equities to rotate; reserve a due slot without
                # resetting the equity cursor or bypassing the global gap.
                if self.next and BTC in symbols:
                    btc_index = symbols.index(BTC)
                    order.remove(btc_index)
                    order.insert(0, btc_index)
                for i in order:
                    symbol = symbols[i]
                    g = group(symbol)
                    if not enabled(symbol, status) or tick < max(self.due.get(symbol, 0), self.group_due[g]):
                        continue
                    prior = self.values.get(symbol)
                    if prior and (symbol in self.obsolete or not source_enabled(prior["source"], status)):
                        prior = None
                    eligible, marker = (True, None) if symbol == BTC else self.off_hours_eligible(symbol, prior, now)
                    if not eligible:
                        continue
                    chosen = symbol
                    if symbol != BTC:
                        self.cursor = (i+1) % len(symbols)
                    self.inflight = symbol
                    self.next = tick+GAP
                    self.due[symbol] = tick+INTERVAL[g]
                    if marker:
                        self.closed_attempts[symbol] = marker
                    break
            if chosen is None:
                return False
            # Only these two public quote actions: no route-level notifications,
            # no portfolio details and no raw MarketTape capture.
            with self.live._config_lock:
                if self.live._config_revision != config:
                    return True
            rate_limited = False
            raw = None
            try:
                raw = self.live.query("btc_ticker" if chosen == BTC else "a_quote",
                                      None if chosen == BTC else chosen, record_market=False)
                value = normalize(chosen, raw, self.wall(), status)
                rate_limited = "RATE_LIMIT" in str(raw.get("fallback_reason", "")) if isinstance(raw, dict) else False
            except Exception as exc:
                value = None
                rate_limited = "LIMIT" in str(getattr(exc, "code", ""))
            if self.stop.is_set():
                return True
            current_rev, current_symbols = self.scope()
            with self.live._config_lock:
                if self.live._config_revision != config:
                    return True
                with self.lock:
                    self.prune(current_symbols, self.wall())
                    if chosen not in current_symbols or rev != current_rev:
                        return True
                    until = self.clock()
                    if rate_limited:
                        self.group_due[group(chosen)] = until + 60
                    if value is not None:
                        previous = self.values.get(chosen)
                        if previous and (timestamp(previous["received_at"]) > timestamp(value["received_at"]) or (
                                previous["source"]==value["source"] and previous["time_kind"]==value["time_kind"]=="event"
                                and timestamp(previous["source_at"]) > timestamp(value["source_at"]))):
                            value = None
                        else:
                            self.values[chosen] = value
                            if not previous or previous['source'] != value['source'] or timestamp(value['received_at']) > timestamp(previous['received_at']):
                                self.obsolete.discard(chosen)
                            self.failures.pop(chosen, None)
                            if value != previous:
                                self.save(chosen, value)
                    if chosen==BTC and self.overview:
                        self.overview.note_watch_btc(raw if value is not None else None,status,market_revision,rate_limited)
                    if value is None:
                        count = min(5, self.failures.get(chosen, 0) + 1)
                        self.failures[chosen] = count
                        self.due[chosen] = until + max(120 if rate_limited else 0, min(900, 30 * 2**count))
            return True
        finally:
            if chosen is not None:
                with self.lock:
                    self.inflight = None
            self.run_lock.release()

    def view(self):
        _, symbols = self.scope()
        with self.live._config_lock, self.lock:
            status = self.live.status()
            revision = getattr(self.live, '_market_revision', self.live._config_revision)
            now = self.wall()
            self.sync_generation(revision)
            self.prune(symbols, now)
            rows = []
            for symbol in symbols:
                value = self.values.get(symbol)
                available = enabled(symbol, status)
                if value and (not available or not source_enabled(value["source"], status)):
                    value = None
                session = "open" if symbol == BTC else a_session(symbol, now)[0]
                if not available:
                    state = "disabled"
                elif self.disabled:
                    state = "paused"
                elif symbol in self.failures:
                    state = "failed"
                elif session == "unknown_calendar":
                    state = session
                elif not value:
                    state = "loading" if self.inflight == symbol else "waiting"
                elif symbol in self.obsolete:
                    state = "stale"
                elif session != "open":
                    state = "closed"
                elif now - timestamp(value["source_at"] or value["received_at"]) >= (60 if symbol == BTC else 120):
                    state = "stale"
                elif value["time_kind"] != "event":
                    state = "unverified"
                else:
                    state = "snapshot"
                rows.append({"symbol": symbol, "state": state, "quote": dict(value) if value else None})
            return {"version": 1, "retention": "approved" if self.file else "session",
                    "paused": self.disabled, "rows": rows}
