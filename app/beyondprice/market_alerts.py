"""Rules evaluate only server-owned, already-requested public observations.

No polling or provider client; no quote values are persisted or sent externally.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone, time as daytime
from decimal import Decimal, InvalidOperation
import json
import re
import sqlite3
from time import time
from uuid import uuid4

from .data.exchange_calendar import market_day
from .workspace import STOCK

CHANNELS = frozenset(("dingtalk", "feishu", "wecom"))
EVENT = "market_threshold"
CST = timezone(timedelta(hours=8))
PUBLIC_A = frozenset(("Galaxy AmazingData", "Tencent Quote", "Sina Finance", "Eastmoney"))
MAX_RULES = 40
MAX_AGE = 60
HEX = re.compile(r"[0-9a-f]{32}")
DEC = re.compile(r"-?(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,8})?")
HOUR = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
STAMP = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00|\+08:00)")


class MarketAlertError(ValueError):
    def __init__(self, status=422, code="MARKET_ALERT_INVALID"):
        super().__init__(code)
        self.status, self.code = status, code


def _decimal(value, *, positive=False):
    if not isinstance(value, str) or not DEC.fullmatch(value):
        raise ValueError()
    parsed = Decimal(value)
    if positive and parsed <= 0:
        raise ValueError()
    return parsed


def _stamp(value):
    if not isinstance(value, str) or not STAMP.fullmatch(value):
        raise ValueError()
    return datetime.fromisoformat(value).timestamp()


def _session(stamp, venue):
    dt = datetime.fromtimestamp(stamp, CST)
    if market_day(venue, dt.date()) != "scheduled_open":
        return None
    if daytime(9,30) <= dt.time() < daytime(11,30):
        return dt.date(), "am"
    if daytime(13) <= dt.time() < daytime(15):
        return dt.date(), "pm"
    return None


def sample(action, requested, record, now):
    """Contract-specific time and scope gate; receipt times never replace event time."""
    if (not isinstance(record, dict) or record.get("synthetic") is not False
            or record.get("stale") is True or record.get("status") in {"unavailable", "partial"}):
        return None
    try:
        if action == "a_quote":
            if not isinstance(requested, str) or not STOCK.fullmatch(requested):
                return None
            venue = "XSHG" if requested.endswith(".SH") else "XSHE"
            if (record.get("source") not in PUBLIC_A or record.get("instrument_id") != requested
                    or record.get("venue") != venue or record.get("market") != "CN_A"
                    or record.get("currency") != "CNY" or record.get("kind") != "quote"
                    or record.get("quote_state") != "reported"
                    or record.get("freshness") != "source_timestamp_validated"):
                return None
            event, received = _stamp(record.get("symbol_time")), _stamp(record.get("received_at"))
            if not (_session(event, venue) is not None and _session(event, venue) == _session(now, venue)):
                return None
            price, change = _decimal(record.get("last_price"), positive=True), None
        elif action == "btc_ticker" and requested is None:
            if (record.get("source") != "OKX_PUBLIC" or record.get("instrument") != "BTC-USDT"
                    or record.get("venue") != "OKX" or record.get("product") != "SPOT"
                    or record.get("currency") != "USDT" or record.get("kind") != "ticker"
                    or record.get("freshness") != "fresh"):
                return None
            event, received = _stamp(record.get("ticker_generated_at")), _stamp(record.get("retrieved_at"))
            price = _decimal(record.get("last_price"), positive=True)
            baseline = _decimal(record.get("open_24h"), positive=True)
            change = (price - baseline) * Decimal(100) / baseline
        else:
            return None
        if not (event <= received <= now and 0 <= now-event < MAX_AGE):
            return None
        return event, price, change
    except (TypeError, ValueError, OverflowError, InvalidOperation, ArithmeticError):
        return None


def quiet(now, start, end):
    if start is None:
        return False
    local = datetime.fromtimestamp(now, CST).strftime("%H:%M")
    return start <= local < end if start < end else local >= start or local < end


def _config(data):
    symbol, metric, op = data["symbol"], data["metric"], data["operator"]
    if not isinstance(symbol, str) or not (symbol == "BTC-USDT" or STOCK.fullmatch(symbol)):
        raise MarketAlertError()
    if metric not in ("price", "change_24h_pct") or op not in ("gte", "lte") or (
            metric == "change_24h_pct" and symbol != "BTC-USDT"):
        raise MarketAlertError()
    try:
        threshold = _decimal(data["threshold"], positive=metric=="price")
        if metric == "change_24h_pct" and not -100 <= threshold <= 100000:
            raise ValueError()
    except (ValueError, ArithmeticError):
        raise MarketAlertError() from None
    start, end, cooldown, channels = (data[k] for k in ("quiet_start", "quiet_end", "cooldown_minutes", "channels"))
    if (start is not None or end is not None) and (
            not isinstance(start, str) or not isinstance(end, str) or start == end
            or not HOUR.fullmatch(start) or not HOUR.fullmatch(end)):
        raise MarketAlertError()
    if (type(cooldown) is not int or not 1 <= cooldown <= 1440 or not isinstance(channels, list)
            or not 1 <= len(channels) <= 3 or not all(isinstance(c, str) and c in CHANNELS for c in channels)
            or len(set(channels)) != len(channels)):
        raise MarketAlertError()
    return symbol, metric, op, format(threshold, "f"), start, end, cooldown, json.dumps(sorted(channels))


class MarketAlerts:
    def __init__(self, notifications, workspace):
        self.im, self.workspace = notifications, workspace
        with closing(self.im._db()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS market_alert_rules (
                    id TEXT PRIMARY KEY, version TEXT NOT NULL, symbol TEXT NOT NULL, metric TEXT NOT NULL,
                    operator TEXT NOT NULL, threshold TEXT NOT NULL, quiet_start TEXT, quiet_end TEXT,
                    cooldown_minutes INTEGER NOT NULL, channels TEXT NOT NULL, enabled INTEGER NOT NULL,
                    last_seen REAL, last_trigger REAL, last_result TEXT NOT NULL, last_checked REAL
                );
                CREATE TABLE IF NOT EXISTS market_alert_channels (
                    rule_id TEXT NOT NULL, rule_version TEXT NOT NULL, channel TEXT NOT NULL,
                    channel_version TEXT NOT NULL, PRIMARY KEY(rule_id,channel)
                );
                CREATE TABLE IF NOT EXISTS market_alert_events (
                    event_id TEXT PRIMARY KEY, rule_id TEXT NOT NULL, rule_version TEXT NOT NULL, observed REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS market_alert_rules_symbol ON market_alert_rules(symbol,enabled);
                CREATE INDEX IF NOT EXISTS market_alert_events_rule ON market_alert_events(rule_id);
            """)
        self.im.market_alerts = self

    def _watch(self):
        value = self.workspace.get()["sections"]["watch"]["value"]
        return set(value["symbols"]) if value else set()

    @staticmethod
    def _iso(stamp):
        return None if stamp is None else datetime.fromtimestamp(stamp, timezone.utc).isoformat()

    def status(self):
        watch = self._watch()
        with closing(self.im._db()) as db:
            rules = []
            for row in db.execute("SELECT * FROM market_alert_rules ORDER BY rowid"):
                (id_, version, symbol, metric, op, threshold, start, end, cooldown, channels, enabled,
                 last_seen, last_trigger, last_result, last_checked) = row
                rules.append(dict(id=id_,version=version,symbol=symbol,metric=metric,operator=op,threshold=threshold,
                                  quiet_start=start,quiet_end=end,cooldown_minutes=cooldown,channels=json.loads(channels),
                                  enabled=bool(enabled),in_watchlist=symbol in watch,last_result=last_result,
                                  last_checked_at=self._iso(last_checked),last_trigger_at=self._iso(last_trigger)))
            available = [channel for channel, in db.execute("SELECT channel FROM im_channels WHERE tested=1")
                         if channel in CHANNELS]
        return dict(rules=rules,watchlist=sorted(watch),available_channels=sorted(available),
                    delivery_allowed=self.im.delivery_allowed,vault_state=self.im.vault.state)

    def _cancel(self, db, id_, now):
        db.execute("UPDATE im_deliveries SET state='canceled',updated=? WHERE event=? AND state='queued' AND event_id IN "
                   "(SELECT event_id FROM market_alert_events WHERE rule_id=?)", (now, EVENT, id_))
        db.execute("DELETE FROM market_alert_channels WHERE rule_id=?", (id_,))

    def revoke_channel(self, db, channel, now):
        ids = db.execute("SELECT DISTINCT rule_id FROM market_alert_channels WHERE channel=?", (channel,)).fetchall()
        for id_, in ids:
            self._cancel(db,id_,now)
            db.execute("UPDATE market_alert_rules SET enabled=0,version=?,last_result='channel_changed' WHERE id=?",
                       (uuid4().hex,id_))

    def reconcile_watch(self, watch):
        now = time()
        with closing(self.im._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for id_, symbol in db.execute("SELECT id,symbol FROM market_alert_rules WHERE enabled=1").fetchall():
                if symbol not in watch:
                    self._cancel(db,id_,now)
                    db.execute("UPDATE market_alert_rules SET enabled=0,version=?,last_result='watch_removed' WHERE id=?",
                               (uuid4().hex,id_))

    def apply(self, data):
        if not isinstance(data, dict):
            raise MarketAlertError()
        action, id_, version = data.get("action"), data.get("id"), data.get("version")
        fields = {"save":{"action","id","version","symbol","metric","operator","threshold","quiet_start","quiet_end","cooldown_minutes","channels"},
                  "enable":{"action","id","version","consent"}, "disable":{"action","id","version"}, "delete":{"action","id","version"}}
        if (not isinstance(action,str) or action not in fields or set(data)!=fields[action]
                or not isinstance(id_,str) or not HEX.fullmatch(id_)
                or (version is not None and (not isinstance(version,str) or not HEX.fullmatch(version)))):
            raise MarketAlertError()
        watch, now = self._watch(), time()
        if action=="enable" and (data["consent"] is not True or not self.im.delivery_allowed):
            raise MarketAlertError(403,"MARKET_ALERT_CONSENT_REQUIRED")
        if action=="enable" and self.im.vault.state!="ready":
            raise MarketAlertError(409,"MARKET_ALERT_VAULT_LOCKED")
        with closing(self.im._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT version,symbol,channels FROM market_alert_rules WHERE id=?", (id_,)).fetchone()
            if (prior[0] if prior else None)!=version:
                raise MarketAlertError(409,"MARKET_ALERT_CHANGED")
            fresh=uuid4().hex
            if action=="save":
                config=_config(data)
                if config[0] not in watch:
                    raise MarketAlertError(409,"MARKET_ALERT_NOT_WATCHED")
                if prior is None and db.execute("SELECT count(*) FROM market_alert_rules").fetchone()[0]>=MAX_RULES:
                    raise MarketAlertError(429,"MARKET_ALERT_LIMIT")
                self._cancel(db,id_,now)
                db.execute("INSERT OR REPLACE INTO market_alert_rules VALUES (?,?,?,?,?,?,?,?,?,?,0,NULL,NULL,'off',NULL)",
                           (id_,fresh,*config))
            elif prior is None:
                raise MarketAlertError(409,"MARKET_ALERT_CHANGED")
            elif action=="delete":
                self._cancel(db,id_,now)
                db.execute("DELETE FROM market_alert_rules WHERE id=?", (id_,))
            elif action=="disable":
                self._cancel(db,id_,now)
                db.execute("UPDATE market_alert_rules SET enabled=0,version=?,last_result='off' WHERE id=?", (fresh,id_))
            else:
                if prior[1] not in watch:
                    raise MarketAlertError(409,"MARKET_ALERT_NOT_WATCHED")
                channels=json.loads(prior[2])
                bindings=[]
                for channel in channels:
                    row=db.execute("SELECT version,tested,sealed FROM im_channels WHERE channel=?", (channel,)).fetchone()
                    if not row or row[1]!=1:
                        raise MarketAlertError(409,"MARKET_ALERT_CHANNEL_UNTESTED")
                    # Existing credentials are decrypted only locally and never returned.
                    self.im.vault.unseal(self.im._binding(channel,row[0]),row[2])
                    bindings.append((id_,fresh,channel,row[0]))
                self._cancel(db,id_,now)
                db.executemany("INSERT INTO market_alert_channels VALUES (?,?,?,?)",bindings)
                db.execute("UPDATE market_alert_rules SET enabled=1,version=?,last_seen=?,last_trigger=NULL,"
                           "last_result='waiting',last_checked=NULL WHERE id=?", (fresh,now,id_))
        return self.status()

    def observe(self, action, requested, record):
        if not self.im.delivery_allowed or self.im.vault.state!="ready" or action not in {"a_quote","btc_ticker"}:
            return
        symbol = "BTC-USDT" if action=="btc_ticker" and requested is None else requested
        with closing(self.im._db()) as db, db:
            # No DB write or provider request on ordinary unmonitored snapshots.
            if not db.execute("SELECT 1 FROM market_alert_rules WHERE symbol=? AND enabled=1",(symbol,)).fetchone():
                return
            watched = symbol in self._watch()
            now=time()
            parsed=sample(action,requested,record,now)
            db.execute("BEGIN IMMEDIATE")
            rows=db.execute("SELECT id,version,metric,operator,threshold,quiet_start,quiet_end,cooldown_minutes,last_seen,last_trigger "
                            "FROM market_alert_rules WHERE symbol=? AND enabled=1",(symbol,)).fetchall()
            for id_,version,metric,op,threshold,start,end,cooldown,last_seen,last_trigger in rows:
                if not watched:
                    self._cancel(db,id_,now)
                    db.execute("UPDATE market_alert_rules SET enabled=0,version=?,last_result='watch_removed',last_checked=? WHERE id=?",
                               (uuid4().hex,now,id_))
                    continue
                def decision(state):
                    db.execute("UPDATE market_alert_rules SET last_result=?,last_checked=? WHERE id=?", (state,now,id_))
                if parsed is None:
                    decision("not_fresh")
                    continue
                event,price,change=parsed
                if last_seen is not None and event<=last_seen:
                    # Preserve previous delivery decision: replay is not a new observation.
                    continue
                db.execute("UPDATE market_alert_rules SET last_seen=? WHERE id=?", (event,id_))
                value=price if metric=="price" else change
                compare=Decimal(threshold)
                if value is None:
                    decision("not_fresh")
                elif quiet(now,start,end):
                    decision("quiet")
                elif not (value>=compare if op=="gte" else value<=compare):
                    decision("below_condition")
                elif last_trigger is not None and now-last_trigger<cooldown*60:
                    decision("cooldown")
                else:
                    channels=db.execute("SELECT a.channel,a.channel_version FROM market_alert_channels a "
                                        "JOIN im_channels c ON c.channel=a.channel AND c.version=a.channel_version AND c.tested=1 "
                                        "WHERE a.rule_id=? AND a.rule_version=?", (id_,version)).fetchall()
                    if not channels:
                        decision("channel_changed")
                        continue
                    event_id=uuid4().hex
                    db.execute("INSERT INTO market_alert_events VALUES (?,?,?,?)",(event_id,id_,version,event))
                    queued=False
                    for channel,ch_version in channels:
                        if self.im._enqueue(db,channel,event_id,ch_version,EVENT,now):
                            queued=True
                        else:
                            db.execute("INSERT OR IGNORE INTO im_deliveries VALUES (?,?,?,?,'queue_full',?,?)",
                                       (channel,event_id,ch_version,EVENT,now,now))
                    db.execute("UPDATE market_alert_rules SET last_trigger=? WHERE id=?",(now,id_))
                    decision("queued" if queued else "queue_full")
        self.im.wake.set()

    def dispatch_state(self, db, channel, event_id, channel_version, now):
        row=db.execute("SELECT e.observed,r.symbol,r.quiet_start,r.quiet_end FROM market_alert_events e "
                       "JOIN market_alert_rules r ON r.id=e.rule_id AND r.version=e.rule_version AND r.enabled=1 "
                       "JOIN market_alert_channels a ON a.rule_id=r.id AND a.rule_version=r.version "
                       "AND a.channel=? AND a.channel_version=? WHERE e.event_id=?",(channel,channel_version,event_id)).fetchone()
        if row is None:
            return "canceled"
        observed,symbol,start,end=row
        if now<observed or now-observed>=MAX_AGE:
            return "expired"
        if symbol!="BTC-USDT":
            venue="XSHG" if symbol.endswith(".SH") else "XSHE"
            if _session(now,venue) is None or _session(now,venue)!=_session(observed,venue):
                return "expired"
        try:
            if symbol not in self._watch() or quiet(now,start,end):
                return "canceled"
        except (sqlite3.Error, ValueError, OSError):
            return "canceled"
        return "sending"

    @staticmethod
    def prune(db):
        db.execute("DELETE FROM market_alert_events WHERE NOT EXISTS "
                   "(SELECT 1 FROM im_deliveries d WHERE d.event_id=market_alert_events.event_id AND d.event=?)",(EVENT,))
