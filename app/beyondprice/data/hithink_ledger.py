"""Loopback-only, opt-in reads of synchronized HiThink Investment Ledger data."""
from contextlib import closing
from calendar import monthrange
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from .ttl_cache import LEDGER_REPORT_CACHE, ttl_for
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
from threading import Lock
from time import monotonic, time

_HOST = "tzzb.10jqka.com.cn"
_VERSION = "2025-06-18"
_MAX = 256 * 1024
_REPORTS = {"profit": "queryPnlSummary", "calendar": "queryDayCalendarSummary",
            "history": "queryMoneyHistory", "closed": "queryClearedPosition"}
_TOOLS = frozenset({"promptAccountSelection", "queryStockPosition", *_REPORTS.values()})
_GROUPS = (("fund_key", "fundKey", "broker_synced"),
           ("rzrq_fund_key", "rzrqFundKey", "margin_synced"),
           ("manual_id", "manualId", "manual"))
_VISIBLE = re.compile(r"^[\x21-\x7e]{1,4096}$")
_ACCOUNT = re.compile(r"^[A-Za-z0-9_./+=:-]{1,256}$")
_AMOUNT = re.compile(r"^-?[0-9]{1,25}(?:\.[0-9]{1,15})?$")
_SYNC = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})?)?$")


class LedgerError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _fail(code="LEDGER_BAD_RESPONSE"):
    raise LedgerError(code)


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            _fail()
        d[k] = v
    return d


def _decode(data):
    def bad_number(_):
        _fail()
    return json.loads(data, object_pairs_hook=_pairs, parse_float=str, parse_constant=bad_number)


def _text(v, limit=80):
    return v if isinstance(v, str) and 0 < len(v) <= limit and v.isprintable() else None


def _amount(v):
    if type(v) is int:
        v = str(v)
    return v if isinstance(v, str) and _AMOUNT.fullmatch(v) else None


def _sync(v):
    return v if isinstance(v, str) and _SYNC.fullmatch(v) else None


class _MCP:
    def __init__(self, token, connect=HTTPSConnection):
        self.token, self.connect, self.session, self.version, self.n = token, connect, None, _VERSION, 0

    def _rpc(self, method, params=None, *, notification=False):
        data = {"jsonrpc": "2.0", "method": method}
        if not notification:
            self.n += 1
            data["id"] = self.n
        if params is not None:
            data["params"] = params
        headers = {"Authorization": "Bearer " + self.token, "Accept": "application/json, text/event-stream",
                   "Accept-Encoding": "identity", "Content-Type": "application/json",
                   "MCP-Protocol-Version": self.version}
        if self.session is not None:
            headers["Mcp-Session-Id"] = self.session
        try:
            with closing(self.connect(_HOST, timeout=5)) as conn:
                conn.request("POST", "/mcp", json.dumps(data, ensure_ascii=True), headers)
                resp = conn.getresponse()
                if resp.status in (401, 403):
                    _fail("LEDGER_AUTH_REQUIRED")
                if resp.status == 429:
                    _fail("LEDGER_LIMITED")
                if resp.status != (202 if notification else 200):
                    _fail("LEDGER_UNAVAILABLE")
                sid = resp.getheader("Mcp-Session-Id")
                if sid is not None:
                    if not _VISIBLE.fullmatch(sid) or (self.session is not None and sid != self.session):
                        _fail()
                    self.session = sid
                if notification:
                    return None
                ctype = (resp.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype == "application/json":
                    raw = resp.read(_MAX + 1)
                    if len(raw) > _MAX:
                        _fail()
                    r = _decode(raw)
                elif ctype == "text/event-stream":
                    r = None
                    chunks = []
                    remain = _MAX
                    # Read until the exact response event, not until a potentially open SSE stream closes.
                    while remain:
                        ln = resp.readline(remain + 1)
                        remain -= len(ln)
                        if remain < 0:
                            _fail()
                        if ln in (b"", b"\n", b"\r\n"):
                            if chunks:
                                candidate = _decode(b"\n".join(chunks))
                                if isinstance(candidate, dict) and candidate.get("id") == self.n:
                                    r = candidate
                                    break
                                chunks.clear()
                            if not ln:
                                break
                        elif ln.startswith(b"data:"):
                            chunks.append(ln[5:].strip())
                else:
                    _fail()
        except (HTTPException, OSError):
            _fail("LEDGER_UNAVAILABLE")
        except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError):
            _fail()
        if (not isinstance(r, dict) or type(r.get("id")) is not int or r["id"] != self.n
                or r.get("jsonrpc") != "2.0" or "error" in r or not isinstance(r.get("result"), dict)):
            _fail()
        return r["result"]

    def tool(self, name, arguments):
        if name not in _TOOLS:
            _fail("LEDGER_INVALID")
        info = self._rpc("initialize", {"protocolVersion": _VERSION, "capabilities": {},
                                        "clientInfo": {"name": "BeyondPrice", "version": "0.1.0"}})
        self.version = info.get("protocolVersion")
        if self.version not in (_VERSION, "2025-03-26"):
            _fail()
        self._rpc("notifications/initialized", notification=True)
        r = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if r.get("isError"):
            _fail()
        payload = r.get("structuredContent")
        if isinstance(payload, dict):
            return payload
        content = r.get("content")
        if (not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict)
                or content[0].get("type") != "text" or not isinstance(content[0].get("text"), str)):
            _fail()
        try:
            payload = _decode(content[0]["text"])
        except (UnicodeError, ValueError, RecursionError, OverflowError):
            _fail()
        if name in _REPORTS.values() and isinstance(payload, list):
            return {"rows": payload}
        if not isinstance(payload, dict):
            _fail()
        return payload


class LedgerAccounts:
    """One local deployment. User authorization is provisioned separately, not reused."""
    def __init__(self, *, token_file=None, token_getter=None, rpc=_MCP, clock=monotonic):
        self._file = token_file if token_file is not None else os.getenv("BP_TZZB_TOKEN_FILE")
        self._token_getter = token_getter
        self._rpc, self._clock = rpc, clock
        self._ids, self._expires, self._next = {}, 0, 0
        self._lock = Lock()

    def status(self):
        return {"configured": bool(self._file), "verified": False, "source": "HiThink Investment Ledger",
                "capability": "synchronized_read_only"}

    def _key(self):
        if self._token_getter is not None:
            token = self._token_getter()
            if token is not None:
                if not isinstance(token, str) or not _VISIBLE.fullmatch(token):
                    _fail("LEDGER_AUTH_REQUIRED")
                return token
        if not self._file:
            _fail("LEDGER_NOT_CONFIGURED")
        try:
            with Path(self._file).open("rb") as f:
                raw = f.read(16385)
            if len(raw) > 16384:
                _fail("LEDGER_AUTH_REQUIRED")
            obj = _decode(raw)
            expiry, token = obj.get("expires_at"), obj.get("access_token")
        except (OSError, ValueError, UnicodeError, AttributeError, RecursionError, OverflowError):
            _fail("LEDGER_AUTH_REQUIRED")
        if (type(expiry) is not int or expiry <= time() or not isinstance(token, str)
                or not _VISIBLE.fullmatch(token)):
            _fail("LEDGER_AUTH_REQUIRED")
        return token

    def report(self, selection, section, page):
        if not isinstance(section, str) or section not in _REPORTS or type(page) is not int or not 1 <= page <= 120:
            _fail("LEDGER_INVALID")
        arg, upstream = selection
        if arg not in {field for _, field, _ in _GROUPS} or not _ACCOUNT.fullmatch(upstream):
            _fail("LEDGER_INVALID")
        args = {field: upstream if field == arg else "" for _, field, _ in _GROUPS}
        today = datetime.now(timezone(timedelta(hours=8))).date()
        end = today
        if section == "calendar":
            month = today.year * 12 + today.month - page
            start = today.replace(year=month//12, month=month%12+1, day=1)
            end = start.replace(day=monthrange(start.year, start.month)[1])
        else:
            if section != "history":
                end -= timedelta(days=30*(page-1))
            start = end - timedelta(days=29)
        if section == "closed":
            args.update(openDate=str(start), closeDate=str(end), groupBy="stock")
        else:
            args.update(startDate=str(start), endDate=str(end))
            if section == "history":
                args.update(page=str(page), count="20")
            else:
                args.update(fundId="", custId="")
        cache_key = (
            "ledger_report",
            sha256(f"{arg}:{upstream}".encode("utf-8")).hexdigest()[:16],
            section,
            page,
            str(start),
            str(end),
        )
        cached = LEDGER_REPORT_CACHE.get(cache_key)
        if cached is not None:
            return {**self.status(), **cached}
        raw = self._rpc(self._key()).tool(_REPORTS[section], args)
        payload = {"start": str(start), "end": str(end), "entries": _entries(raw), "page": page}
        LEDGER_REPORT_CACHE.set(cache_key, payload, ttl_for("ledger_report"))
        return {**self.status(), **payload}

    def read(self, body, *, selection=False):
        action = body.get("action")
        if action not in ("accounts", "positions") or set(body) != ({"action"} if action == "accounts" else {"action", "id"}):
            _fail("LEDGER_INVALID")
        if action == "positions" and (not isinstance(body["id"], str) or not re.fullmatch("[a-f0-9]{32}", body["id"])):
            _fail("LEDGER_INVALID")
        if not self._lock.acquire(blocking=False):
            _fail("LEDGER_LIMITED")
        try:
            token = self._key()
            digest = sha256(token.encode("ascii")).digest()
            now = self._clock()
            if action == "positions":
                args_record = self._ids.get(body["id"])
                if now >= self._expires or not args_record or args_record[0] != digest:
                    _fail("LEDGER_SELECTION_EXPIRED")
            if now < self._next:
                _fail("LEDGER_LIMITED")
            self._next = now + 0.6
            client = self._rpc(token)
            if action == "accounts":
                self._ids, self._expires = {}, 0
                raw = client.tool("promptAccountSelection", {"scope": "stock"})
                if not any(key in raw for key, _, _ in _GROUPS):
                    _fail()
                ids, rows = {}, []
                for key, arg, group in _GROUPS:
                    items = raw.get(key, [])
                    if not isinstance(items, list) or len(items) > 100 or len(rows) + len(items) > 100:
                        _fail()
                    for item in items:
                        if not isinstance(item, dict) or not isinstance(item.get("id"), (str, int)):
                            _fail()
                        if item.get("param", arg) != arg:
                            _fail()
                        upstream_id = str(item["id"])
                        if not _ACCOUNT.fullmatch(upstream_id):
                            _fail()
                        sync = _sync(item.get("lastSyncTime"))
                        public_id = secrets.token_hex(16)
                        ids[public_id] = (digest, arg, upstream_id, sync)
                        rows.append({"id": public_id, "name": _text(item.get("name")),
                                     "kind": group, "last_sync_at": sync})
                self._names = {r["id"]: r["name"] for r in rows}
                self._ids, self._expires = ids, self._clock() + 600
                return {**self.status(), "accounts": rows}
            _, arg, upstream_id, sync = args_record
            args = {field: upstream_id if field == arg else "" for _, field, _ in _GROUPS}
            data = client.tool("queryStockPosition", args)
            holdings = data.get("holdings")
            if not isinstance(holdings, list) or len(holdings) > 500:
                _fail()
            rows = []
            for holding in holdings:
                if not isinstance(holding, dict) or _amount(holding.get("holdQuantity")) is None:
                    _fail()
                name = _text(holding.get("stockName"))
                rows.append({"name": name, "quantity": _amount(holding.get("holdQuantity")),
                             "cost": _amount(holding.get("costPrice")),
                             "last_price": _amount(holding.get("currentPrice")),
                             "market_value": _amount(holding.get("marketValue"))})
            result = {**self.status(), "id": body["id"], "last_sync_at": sync,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "assets": _amount(data.get("totalAsset")), "liabilities": _amount(data.get("totalLiability")),
                    "holdings": rows}
            result["ledger_name"] = self._names.get(body["id"])
            return (result, [arg, upstream_id]) if selection else result
        finally:
            self._lock.release()


def _entries(raw):
    """Preserve provider field paths and units. Never forward account identifiers."""
    entries = []

    def visit(value, path):
        if len(path) > 10 or len(entries) >= 6000:
            _fail()
        if isinstance(value, dict):
            for key, child in value.items():
                if not re.fullmatch(r"[\w.:%() /-]{1,64}", key) or re.search(
                        "token|secret|password|account|fundkey|manualid|custid|fundid|授权|账号|密钥", key, re.I):
                    continue
                visit(child, path+[key])
        elif isinstance(value, list):
            for i, child in enumerate(value):
                visit(child, path+[i+1])
        elif value is None or isinstance(value, (int, str, bool)):
            if len(str(value)) <= 160:
                entries.append([path, value])
    visit(raw, [])
    if raw and not entries and not any(v == [] for v in raw.values()):
        _fail()
    return entries
