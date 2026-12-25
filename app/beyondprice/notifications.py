"""Local, opt-in IM notifications. No research content enters webhook payloads."""
from __future__ import annotations

from base64 import b64encode
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from hmac import new as hmac_new
from http.client import HTTPSConnection, HTTPException
import ipaddress
import json
import os
import re
import socket
import sqlite3
from threading import BoundedSemaphore, Event, Thread, Timer
from time import time
from urllib.parse import quote_plus, urlsplit
from uuid import uuid4

from .credential_vault import CredentialVault, VaultError

CHANNELS = {
    "dingtalk": ("oapi.dingtalk.com", r"/robot/send\?access_token=[A-Za-z0-9_-]{8,160}"),
    "feishu": ("open.feishu.cn", r"/open-apis/bot/v2/hook/[A-Za-z0-9_-]{8,160}"),
    "wecom": ("qyapi.weixin.qq.com", r"/cgi-bin/webhook/send\?key=[A-Za-z0-9_-]{8,160}"),
}
MESSAGES = {
    "market_threshold": "BeyondPrice / 价格之外：一项自选公开行情达到本机设定的阈值，请回到本机查看。A public-market threshold was met. Open your local workspace.",
    "test": "BeyondPrice / 价格之外：IM 通道测试 · Notification test.",
    "research_completed": "BeyondPrice / 价格之外：一项投研已完成，请回到本机查看。Research complete. Open your local workspace.",
}
MAX_RESPONSE = 8192
MAX_PENDING = 200
MAX_HISTORY = 2000
DNS_SLOT = BoundedSemaphore(1)
TTL = 900

class NotificationError(ValueError):
    def __init__(self, status=422, code="IM_INVALID"):
        super().__init__(code)
        self.status, self.code = status, code


def endpoint(channel, url):
    if channel not in CHANNELS or not isinstance(url, str) or len(url) > 512:
        raise NotificationError()
    host, expression = CHANNELS[channel]
    if not re.fullmatch(r"https://" + re.escape(host) + expression, url):
        raise NotificationError()
    parsed = urlsplit(url)
    return host, parsed.path + ("?" + parsed.query if parsed.query else "")


def payload_for(channel, url, secret, event, *, now=None):
    host, target = endpoint(channel, url)
    if event not in MESSAGES or not isinstance(secret, str) or len(secret) > 256 or (
        secret and (not secret.isprintable() or secret != secret.strip())
    ) or (channel == "wecom" and secret):
        raise NotificationError()
    stamp = time() if now is None else now
    text = MESSAGES[event]
    if channel == "feishu":
        payload = {"msg_type": "text", "content": {"text": text}}
        if secret:
            ts = str(int(stamp))
            # Feishu HMAC uses timestamp + newline + secret as the KEY,
            # with an empty message, and sends both fields in the JSON body.
            sign = hmac_new((ts + "\n" + secret).encode(), b"", sha256).digest()
            payload.update(timestamp=ts, sign=b64encode(sign).decode("ascii"))
    else:
        payload = {"msgtype": "text", "text": {"content": text}}
        if channel == "dingtalk" and secret:
            ts = str(int(stamp * 1000))
            sign = hmac_new(secret.encode(), (ts + "\n" + secret).encode(), sha256).digest()
            target += "&timestamp=" + ts + "&sign=" + quote_plus(b64encode(sign).decode("ascii"))
    return host, target, payload


def _resolve_public(host):
    # A single bounded DNS helper prevents a stalled system resolver from
    # creating unbounded threads. Only native public IPv4 is used (no NAT64).
    if not DNS_SLOT.acquire(blocking=False):
        return None
    done, found = Event(), []
    def resolve():
        try:
            infos = socket.getaddrinfo(host, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
            addresses = [ipaddress.IPv4Address(info[4][0]) for info in infos]
            if addresses and all(a.is_global and not a.is_multicast and not a.is_reserved for a in addresses):
                found.append(str(addresses[0]))
        except (OSError, ValueError):
            pass
        finally:
            DNS_SLOT.release()
            done.set()
    try:
        Thread(target=resolve, daemon=True, name="bp-im-dns").start()
    except RuntimeError:
        DNS_SLOT.release()
        return None
    return found[0] if done.wait(2) and found else None


class PinnedHTTPS(HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, 443, timeout=3)
        self.address = address

    def connect(self):
        sock = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _post(host, target, payload):
    """No redirects, proxy, re-resolution, raw response or exception logging."""
    address = _resolve_public(host)
    if not address:
        return "blocked", None
    connection = PinnedHTTPS(host, address)
    timer = None
    try:
        connection.connect()
        raw_sock = connection.sock
        def abort():
            try:
                raw_sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = Timer(5, abort)
        timer.daemon = True
        timer.start()
        connection.request("POST", target, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                           {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
                            "Accept-Encoding": "identity", "Connection": "close"})
        with closing(connection.getresponse()) as reply:
            if reply.status != 200:
                if 300 <= reply.status < 500:
                    return "rejected", None
                return "uncertain", None
            if reply.getheader("Content-Encoding", "identity").lower() != "identity":
                return "uncertain", None
            raw = reply.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                return "uncertain", None
            def unique(pairs):
                result = {}
                for k, v in pairs:
                    if k in result:
                        raise ValueError()
                    result[k] = v
                return result
            return "response", json.loads(raw, object_pairs_hook=unique)
    except (OSError, HTTPException, ValueError, UnicodeError, RecursionError):
        # The upstream may have received a request even after a lost response.
        return "uncertain", None
    finally:
        if timer:
            timer.cancel()
        connection.close()


def deliver(channel, url, secret, event):
    host, target, payload = payload_for(channel, url, secret, event)
    status, response = _post(host, target, payload)
    if status != "response":
        return status
    if type(response) is not dict:
        return "uncertain"
    keys = ("code", "StatusCode") if channel == "feishu" else ("errcode",)
    codes = [response[key] for key in keys if key in response]
    if not codes or any(type(code) is not int for code in codes):
        return "uncertain"
    return "accepted" if all(code == 0 for code in codes) else "rejected"


class Notifications:
    """Outbox in the report SQLite database, so new report and its intents commit together."""

    def __init__(self, workspace, *, transport=None):
        self.path = workspace / "ai-research.sqlite3"
        self.vault = CredentialVault(workspace)
        # Production outbound delivery requires explicit deployment authorization.
        # Injected transports are available only to local Python test harnesses.
        self.delivery_allowed = transport is not None or os.getenv("BP_ENABLE_IM_DELIVERY") == "1"
        # A separate explicit-only deployment gate never authorizes subscriptions.
        self.test_allowed = self.delivery_allowed or os.getenv("BP_ENABLE_IM_TEST_DELIVERY") == "1"
        self.transport = transport if transport is not None else deliver
        self.stop = Event()
        self.wake = Event()
        self._thread = None
        self.market_alerts = None
        with closing(self._db()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS im_channels (
                    channel TEXT PRIMARY KEY, version TEXT NOT NULL, sealed BLOB NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
                    tested INTEGER NOT NULL DEFAULT 0 CHECK(tested IN (0,1))
                );
                CREATE TABLE IF NOT EXISTS im_deliveries (
                    channel TEXT NOT NULL, event_id TEXT NOT NULL, version TEXT NOT NULL,
                    event TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL,
                    updated REAL NOT NULL, PRIMARY KEY(channel,event_id)
                );
                CREATE INDEX IF NOT EXISTS im_delivery_pending ON im_deliveries(state,created);
            """)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=3)
        db.execute("PRAGMA secure_delete=ON")
        return db

    def start(self):
        # Locked/unconfigured vault never sends from a former configuration.
        if self.test_allowed and self.vault.state == "ready":
            if not self.delivery_allowed:
                # Test-only mode requires a new explicit click after startup.
                # Retain canceled rows/IDs for idempotency and the audit trail.
                with closing(self._db()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("UPDATE im_deliveries SET state='canceled',updated=? "
                               "WHERE state='queued' AND event='test'", (time(),))
            self._thread = Thread(target=self._loop, daemon=True, name="bp-im-delivery")
            self._thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self._thread is not None:
            self._thread.join(timeout=12)

    def status(self):
        def stamp(value):
            return datetime.fromtimestamp(value, timezone.utc).isoformat()
        with closing(self._db()) as db:
            channels = {}
            for key, version, enabled, tested in db.execute("SELECT channel,version,enabled,tested FROM im_channels"):
                if key in CHANNELS:
                    channels[key] = {"channel": key, "configured": True, "version": version,
                                     "enabled": bool(enabled), "tested": bool(tested)}
            if self.market_alerts is not None:
                active = {key for key, in db.execute("SELECT DISTINCT a.channel FROM market_alert_channels a "
                                                    "JOIN market_alert_rules r ON r.id=a.rule_id AND r.version=a.rule_version AND r.enabled=1 "
                                                    "JOIN im_channels c ON c.channel=a.channel AND c.version=a.channel_version AND c.tested=1")}
                for key, item in channels.items():
                    item["market_subscribed"] = key in active
            history = [{"channel": channel, "event": event, "state": state,
                        "created_at": stamp(created), "updated_at": stamp(updated)}
                       for channel, event, state, created, updated in db.execute(
                           "SELECT channel,event,state,created,updated FROM im_deliveries "
                           "ORDER BY created DESC,rowid DESC LIMIT 30")]
            return {"vault_state": self.vault.state, "delivery_allowed": self.delivery_allowed,
                    "test_allowed": self.test_allowed, "channels": [
                channels.get(key, {"channel": key, "configured": False, "version": None,
                                   "enabled": False, "tested": False}) for key in CHANNELS],
                    "deliveries": history}

    @staticmethod
    def _binding(channel, version):
        return ["im-channel-v1", channel, version]

    def apply(self, data):
        if not isinstance(data, dict):
            raise NotificationError()
        action, channel, version = data.get("action"), data.get("channel"), data.get("version")
        if not isinstance(channel, str) or channel not in CHANNELS:
            raise NotificationError()
        fields = {
            "save": {"action", "channel", "version", "url", "secret"},
            "enable": {"action", "channel", "version", "consent"},
            "disable": {"action", "channel", "version"},
            "delete": {"action", "channel", "version"},
            "test": {"action", "channel", "version", "consent", "event_id"},
        }
        if not isinstance(action, str) or action not in fields or set(data) != fields[action]:
            raise NotificationError()
        if version is not None and (not isinstance(version, str) or not re.fullmatch("[0-9a-f]{32}", version)):
            raise NotificationError()
        if action in {"enable", "test"} and data["consent"] is not True:
            raise NotificationError(403, "IM_CONSENT_REQUIRED")
        if ((action == "enable" and not self.delivery_allowed)
                or (action == "test" and not self.test_allowed)):
            raise NotificationError(403, "IM_DELIVERY_DISABLED")
        if action in {"save", "enable", "test"} and self.vault.state != "ready":
            raise NotificationError(409, "IM_VAULT_LOCKED")
        now = time()
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT version,enabled,tested,sealed FROM im_channels WHERE channel=?", (channel,)).fetchone()
            if (existing[0] if existing else None) != version:
                raise NotificationError(409, "IM_CONFIGURATION_CHANGED")
            if action == "save":
                url, secret = data["url"], data["secret"]
                payload_for(channel, url, secret, "test")
                fresh = uuid4().hex
                sealed = self.vault.seal(self._binding(channel, fresh), {"url": url, "secret": secret})
                db.execute("INSERT OR REPLACE INTO im_channels VALUES (?,?,?,0,0)", (channel, fresh, sealed))
                db.execute("UPDATE im_deliveries SET state='canceled',updated=? WHERE channel=? AND state='queued'", (now, channel))
            elif not existing:
                raise NotificationError(409, "IM_NOT_CONFIGURED")
            elif action == "delete":
                db.execute("DELETE FROM im_channels WHERE channel=?", (channel,))
                db.execute("UPDATE im_deliveries SET state='canceled',updated=? WHERE channel=? AND state='queued'", (now, channel))
            elif action == "disable":
                db.execute("UPDATE im_channels SET enabled=0 WHERE channel=?", (channel,))
                db.execute("UPDATE im_deliveries SET state='canceled',updated=? WHERE channel=? AND state='queued'", (now, channel))
            elif action == "enable":
                if not existing[2]:
                    raise NotificationError(409, "IM_TEST_REQUIRED")
                self.vault.unseal(self._binding(channel, version), existing[3])
                db.execute("UPDATE im_channels SET enabled=1 WHERE channel=?", (channel,))
            elif action == "test":
                event_id = data["event_id"]
                if not isinstance(event_id, str) or not re.fullmatch("[0-9a-f]{32}", event_id):
                    raise NotificationError()
                prior = db.execute("SELECT event,version FROM im_deliveries WHERE channel=? AND event_id=?", (channel, event_id)).fetchone()
                if prior:
                    if prior != ("test", version):
                        raise NotificationError(409, "IM_CONFIGURATION_CHANGED")
                else:
                    if db.execute("SELECT 1 FROM im_deliveries WHERE channel=? AND event='test' AND created>?", (channel, now-30)).fetchone():
                        raise NotificationError(429, "IM_TEST_RATE_LIMIT")
                    self.vault.unseal(self._binding(channel, version), existing[3])
                    if not self._enqueue(db, channel, event_id, version, "test", now):
                        raise NotificationError(429, "IM_QUEUE_FULL")
            if action in {"save", "delete", "disable"} and self.market_alerts is not None:
                self.market_alerts.revoke_channel(db, channel, now)
        self.wake.set()
        return self.status()

    @staticmethod
    def _enqueue(db, channel, event_id, version, event, now):
        if db.execute("SELECT count(*) FROM im_deliveries WHERE state IN ('queued','sending')").fetchone()[0] >= MAX_PENDING:
            return False
        db.execute("INSERT OR IGNORE INTO im_deliveries VALUES (?,?,?,?,'queued',?,?)",
                   (channel, event_id, version, event, now, now))
        return True

    def enqueue_research(self, db, report_id):
        # Called inside the new report transaction, never for an idempotent replay.
        if not self.delivery_allowed or self.vault.state != "ready":
            return True
        now = time()
        # A notification-specific constraint/queue error must not discard an
        # already-billed model result. Roll back only its outbox writes.
        db.execute("SAVEPOINT im_enqueue")
        try:
            for channel, version in db.execute("SELECT channel,version FROM im_channels WHERE enabled=1 AND tested=1").fetchall():
                if channel in CHANNELS:
                    if not self._enqueue(db, channel, report_id, version, "research_completed", now):
                        # Record saturation explicitly; no retry/fake success.
                        db.execute("INSERT OR IGNORE INTO im_deliveries VALUES (?,?,?,'research_completed','queue_full',?,?)",
                                   (channel, report_id, version, now, now))
        except sqlite3.Error:
            db.execute("ROLLBACK TO im_enqueue")
            db.execute("RELEASE im_enqueue")
            return False
        db.execute("RELEASE im_enqueue")
        self.wake.set()
        return True

    def _take(self):
        now = time()
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE im_deliveries SET state='expired',updated=? WHERE state='queued' AND created<?", (now, now-TTL))
            db.execute("UPDATE im_deliveries SET state='uncertain',updated=? WHERE state='sending' AND updated<?", (now, now-30))
            db.execute("DELETE FROM im_deliveries WHERE rowid IN (SELECT rowid FROM im_deliveries "
                       "WHERE state NOT IN ('queued','sending') ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET ?)", (MAX_HISTORY,))
            if self.market_alerts is not None:
                self.market_alerts.prune(db)
            row = db.execute("SELECT d.channel,d.event_id,d.version,d.event,c.version,c.enabled,c.sealed FROM im_deliveries d "
                             "LEFT JOIN im_channels c ON c.channel=d.channel WHERE d.state='queued' "
                             "AND ((? AND d.event='test') OR (? AND d.event IN ('market_threshold','research_completed'))) "
                             "AND NOT EXISTS(SELECT 1 FROM im_deliveries recent WHERE recent.channel=d.channel "
                             "AND recent.state NOT IN ('queued','canceled','expired','queue_full') AND recent.updated>?) "
                             "ORDER BY d.created,d.rowid LIMIT 1",
                             (self.test_allowed, self.delivery_allowed, now-5)).fetchone()
            if not row:
                return None
            channel, event_id, version, event, current, enabled, sealed = row
            state = "canceled"
            if channel in CHANNELS and current == version:
                if event == "market_threshold" and self.delivery_allowed and self.market_alerts is not None:
                    state = self.market_alerts.dispatch_state(db, channel, event_id, version, now)
                elif ((event == "test" and self.test_allowed)
                      or (event == "research_completed" and self.delivery_allowed and enabled)):
                    state = "sending"
            eligible = state == "sending"
            db.execute("UPDATE im_deliveries SET state=?,updated=? WHERE channel=? AND event_id=?", (state, now, channel, event_id))
            if eligible:
                return channel, event_id, version, event, sealed
            return None

    def _finish(self, channel, event_id, version, event, result):
        with closing(self._db()) as db, db:
            updated = db.execute("UPDATE im_deliveries SET state=?,updated=? WHERE channel=? AND event_id=? AND state='sending'",
                                 (result, time(), channel, event_id))
            if updated.rowcount and event == "test" and result == "accepted":
                db.execute("UPDATE im_channels SET tested=1 WHERE channel=? AND version=?", (channel, version))

    def _loop(self):
        while not self.stop.is_set():
            try:
                row = self._take()
                if row:
                    channel, event_id, version, event, sealed = row
                    try:
                        if self.stop.is_set():
                            self._finish(channel, event_id, version, event, "uncertain")
                            return
                        # Defense in depth: a claimed event must still match the
                        # process's deployment permission before opening a credential.
                        if not ((event == "test" and self.test_allowed)
                                or (event in {"market_threshold", "research_completed"} and self.delivery_allowed)):
                            self._finish(channel, event_id, version, event, "canceled")
                            continue
                        config = self.vault.unseal(self._binding(channel, version), sealed)
                        url, secret = config["url"], config["secret"]
                        payload_for(channel, url, secret, event)
                    except Exception:
                        result = "blocked"
                    else:
                        try:
                            result = self.transport(channel, url, secret, event)
                            if result not in {"accepted", "blocked", "rejected", "uncertain"}:
                                result = "uncertain"
                        except Exception:
                            result = "uncertain"
                    self._finish(channel, event_id, version, event, result)
                    continue
            except sqlite3.Error:
                pass
            self.wake.wait(1)
            self.wake.clear()
