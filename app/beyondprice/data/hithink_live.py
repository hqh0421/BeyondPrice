"""Read-only HiThink Financial-API. Never logs secrets or upstream content."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import http.client
import json
from threading import Lock
import re
import unicodedata
from time import monotonic
from urllib.parse import urlencode

from .hithink_events import EVENT_PATHS, EVENT_ROW_KEYS, event_params, normalize_event
from .hithink_statements import STATEMENT_PATHS, normalize_statement, statement_request
from .source_normalize import CST, UTC, EPOCH, ContractError, _ms, _values, _amount

HOST = "fuyao.aicubes.cn"
TICKER_SEARCH = "/api/meta/tickers/search"
TICKER_CATALOG = "/api/meta/tickers/list"
TICKER_CATALOG_LIMIT = 10_000
TICKER_CATALOG_TTL = 30 * 60
QUOTE = "/api/a-share/prices/snapshot"
DAILY = "/api/a-share/prices/historical"
NOTICE = "/api/news/notice/list"
NOTICE_DETAIL = "/api/news/notice/detail"
COMPANY_ACTIONS = frozenset((*STATEMENT_PATHS, *EVENT_PATHS, "a_notices"))
SOURCE = "HiThink Financial-API"
MAX_BYTES = 256 * 1024
TIMEOUT = 5


def _response_limit(path):
    if path == TICKER_CATALOG:
        return 4 * 1024 * 1024
    return 1024 * 1024 if path == EVENT_PATHS["a_dragon_tiger"] else MAX_BYTES


class HiThinkError(RuntimeError):
    def __init__(self, code, retry_after=None):
        self.code, self.retry_after = code, retry_after
        super().__init__(code)


def _fail(code):
    raise HiThinkError(code)


def _wire(path, params, key):
    if path not in (QUOTE, DAILY, NOTICE, NOTICE_DETAIL, TICKER_SEARCH, TICKER_CATALOG, "/api/a-share-index/prices/snapshot", "/api/a-share-index/prices/historical", *STATEMENT_PATHS.values(), *EVENT_PATHS.values()):
        _fail("HITHINK_INVALID_SCOPE")
    conn = http.client.HTTPSConnection(HOST, timeout=TIMEOUT)
    expires = monotonic() + TIMEOUT
    try:
        conn.request("GET", path + "?" + urlencode(params),
                     headers={"Accept":"application/json", "X-api-key":key})
        response = conn.getresponse()
        if response.status != 200:
            return response.status, response.getheader("Retry-After"), b""
        limit = _response_limit(path)
        size = response.getheader("Content-Length")
        if size is not None and (not re.fullmatch(r"[0-9]{1,9}", size) or int(size)>limit):
            _fail("HITHINK_BAD_RESPONSE")
        chunks, left = [], limit + 1
        while left and (remaining := expires - monotonic()) > 0:
            if conn.sock is not None:
                conn.sock.settimeout(remaining)
            block = response.read1(min(left, 16384))
            if not block:
                break
            chunks.append(block)
            left -= len(block)
        if monotonic() > expires:
            _fail("HITHINK_UNAVAILABLE")
        if not left:
            _fail("HITHINK_BAD_RESPONSE")
        return 200, None, b"".join(chunks)
    except (OSError, ValueError, http.client.HTTPException):
        raise HiThinkError("HITHINK_UNAVAILABLE") from None
    finally:
        conn.close()


def _no_dupe(pairs):
    result = {}
    for k,v in pairs:
        if k in result:
            _fail("HITHINK_BAD_RESPONSE")
        result[k] = v
    return result


def _symbol(s):
    if not isinstance(s,str) or not re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", s):
        _fail("HITHINK_INVALID_SCOPE")
    return s


def _iso(dt):
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _scope(symbol, kind, batch, now):
    return dict(source=SOURCE, synthetic=False, market="CN_A",
                instrument_id=symbol, venue="XSHG" if symbol.endswith(".SH") else "XSHE",
                currency="CNY", kind=kind, provider_batch_at=batch, received_at=_iso(now))


def _filing_text(value, max_chars):
    # Only plain text from explicitly documented fields; no HTML or partial quotes.
    if (isinstance(value, str) and len(value) <= max_chars
            and all(c.isprintable() and c not in "<>" for c in value)):
        return value.strip() or None
    return None


class HiThinkClient:
    """Use one shared instance per configured provider; serial fail-fast rate guard."""
    def __init__(self, key, *, transport=_wire, clock=lambda: datetime.now(UTC), mono=monotonic):
        if (not isinstance(key,str) or not 1<=len(key)<=512
                or any(ord(c)<33 or ord(c)>126 for c in key)):
            _fail("HITHINK_NOT_CONFIGURED")
        self._key, self._transport, self._clock, self._mono = key, transport, clock, mono
        self._lock, self._next, self._unavailable_until = Lock(), 0, 0
        self._catalog_lock, self._catalog_cache = Lock(), None

    def _fetch(self, path, params):
        if not self._lock.acquire(blocking=False):
            raise HiThinkError("HITHINK_RATE_LIMIT", 1)
        try:
            now = self._mono()
            if now < self._unavailable_until:
                _fail("HITHINK_UNAVAILABLE")
            if now < self._next:
                raise HiThinkError("HITHINK_RATE_LIMIT", max(1, int(self._next-now+0.999)))
            self._next = now + 1
            try:
                status, delay, raw = self._transport(path, params, self._key)
            except HiThinkError as exc:
                if exc.code == "HITHINK_UNAVAILABLE":
                    self._unavailable_until = self._mono() + 8
                raise
            if status == 429:
                self._cooldown(delay)
            if status in (401,403):
                _fail("HITHINK_NOT_AUTHORIZED")
            if status == 408 or (type(status) is int and 500 <= status <= 599):
                self._unavailable_until = self._mono() + 8
                _fail("HITHINK_UNAVAILABLE")
            if status != 200:
                _fail("HITHINK_UPSTREAM_REJECTED")
            if type(raw) is not bytes or not 0 < len(raw) <= _response_limit(path):
                _fail("HITHINK_BAD_RESPONSE")
            try:
                envelope = json.loads(raw.decode("utf-8"), parse_float=Decimal,
                                      parse_constant=lambda _: _fail("HITHINK_BAD_RESPONSE"),
                                      object_pairs_hook=_no_dupe)
            except (ValueError, RecursionError, ArithmeticError):
                raise HiThinkError("HITHINK_BAD_RESPONSE") from None
            if not isinstance(envelope,dict) or type(envelope.get("code")) is not int:
                _fail("HITHINK_BAD_RESPONSE")
            if envelope["code"] == 4001:
                self._cooldown(None)
            if envelope["code"] in {2001, 2003}:
                _fail("HITHINK_NOT_AUTHORIZED")
            if envelope["code"] != 0:
                _fail("HITHINK_UPSTREAM_REJECTED")
            data = envelope.get("data")
            if path == NOTICE_DETAIL:
                if not isinstance(data, dict):
                    _fail("HITHINK_BAD_RESPONSE")
                return data
            row_key = EVENT_ROW_KEYS.get(path, "items" if path == NOTICE else "item")
            if not isinstance(data,dict) or not isinstance(data.get(row_key),list):
                _fail("HITHINK_BAD_RESPONSE")
            received = self._clock().astimezone(UTC)
            if path in EVENT_ROW_KEYS:
                return data, None, received
            stamp = data.get("timestamp")
            if stamp is None:
                batch = None
            elif type(stamp) is int:
                try:
                    instant = _ms(stamp)
                except ContractError:
                    raise HiThinkError("HITHINK_BAD_RESPONSE") from None
                if instant > received + timedelta(seconds=30):
                    _fail("HITHINK_BAD_RESPONSE")
                batch = _iso(instant)
            else:
                _fail("HITHINK_BAD_RESPONSE")
            return data[row_key], batch, received
        finally:
            self._lock.release()

    def _cooldown(self, delay):
        seconds = (max(5, min(3600, int(delay))) if isinstance(delay,str)
                   and re.fullmatch(r"[0-9]{1,8}",delay) else 60)
        self._next = self._mono()+seconds
        raise HiThinkError("HITHINK_RATE_LIMIT", seconds)

    def filing_detail(self, symbol, notice):
        """Open only an indexed notice and match its returned identity before use."""
        symbol = _symbol(symbol)
        if not isinstance(notice, dict):
            _fail("HITHINK_INVALID_SCOPE")
        ident, title, day = (notice.get(k) for k in ("id", "title", "published_on"))
        if (not isinstance(ident, str) or not re.fullmatch(r"[0-9]{1,24}", ident)
                or not _filing_text(title, 512) or not isinstance(day, str)
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)):
            _fail("HITHINK_INVALID_SCOPE")
        result = self._fetch(NOTICE_DETAIL, {"seq": ident})
        returned_title = _filing_text(result.get("title"), 512)
        if (result.get("seq") != ident or returned_title != title
                or result.get("thscode", symbol) != symbol):
            _fail("HITHINK_BAD_RESPONSE")
        period = _filing_text(result.get("report_period"), 24)
        summary = result.get("summary")
        items = summary.get("items") if isinstance(summary, dict) else None
        interpretations = []
        if isinstance(items, list):
            for item in items[:3]:
                if not isinstance(item, dict):
                    continue
                heading = _filing_text(item.get("title"), 72)
                content = _filing_text(item.get("content"), 420)
                if heading and content:
                    interpretations.append({"title": heading, "content": content})
        return {"id": ident, "title": title, "published_on": day, "report_period": period,
                "interpretations": interpretations}

    def search_stocks(self, keyword):
        if not isinstance(keyword, str) or len(keyword) > 64:
            _fail("HITHINK_INVALID_SCOPE")
        keyword = unicodedata.normalize("NFKC", keyword).strip()
        if not 1 <= len(keyword) <= 24 or not re.fullmatch(
            r"[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9\u3400-\u9fff .&-]*", keyword
        ):
            _fail("HITHINK_INVALID_SCOPE")
        # The live search endpoint can miss numeric fragments despite its
        # documented substring semantics. Match these against the official
        # ticker list in memory; never manufacture six-digit codes.
        numeric = re.fullmatch(r"[0-9]{1,6}(?:[.](?:S|SH|SZ)?)?", keyword.upper())
        if numeric:
            _, catalog, batch, received, capped = self._stock_catalog()
            needle = keyword.upper()
            found = {code: name for code, name in catalog.items() if needle in code}
        else:
            rows, batch, received = self._fetch(TICKER_SEARCH, {
                "q": keyword, "asset_type": "a-share", "limit": 20,
            })
            if len(rows) > 20:
                _fail("HITHINK_BAD_RESPONSE")
            found, capped = self._search_candidates(rows), len(rows) == 20
        needle = keyword.casefold()
        def rank(item):
            code, name = item
            fields = (code.casefold(), code[:6], unicodedata.normalize("NFKC", name).casefold())
            return (0 if needle in fields else 1 if any(x.startswith(needle) for x in fields)
                    else 2 if any(needle in x for x in fields) else 3)
        return {"source": SOURCE, "market": "CN_A", "synthetic": False,
                "received_at": _iso(received), "provider_batch_at": batch,
                "possibly_more": capped or len(found) > 12,
                "items": [{"symbol": code, "name": name} for code, name in
                          sorted(found.items(), key=rank)[:12]]}

    def ticker_labels(self, symbols):
        if (not isinstance(symbols, list) or not 1 <= len(symbols) <= 20
                or not all(isinstance(code, str) and re.fullmatch(r"[0-9]{6}[.](SH|SZ)", code)
                           for code in symbols)
                or len(set(symbols)) != len(symbols)):
            _fail("HITHINK_INVALID_SCOPE")
        _, catalog, batch, received, _ = self._stock_catalog()
        items = []
        for code in symbols:
            name = catalog.get(code)
            if name and re.search(r"[\u3400-\u9fff]", name):
                items.append({"symbol": code, "name": name})
        return {"source": SOURCE, "market": "CN_A", "synthetic": False, "items": items,
                "provider_batch_at": batch, "received_at": _iso(received)}

    def _stock_catalog(self):
        with self._catalog_lock:
            cached = self._catalog_cache
            if cached and self._mono() < cached[0]:
                return cached
            rows, batch, received = self._fetch(TICKER_CATALOG, {
                "asset_type": "a-share", "limit": TICKER_CATALOG_LIMIT, "offset": 0,
            })
            if len(rows) > TICKER_CATALOG_LIMIT:
                _fail("HITHINK_BAD_RESPONSE")
            entries = self._search_candidates(rows)
            if not entries:
                _fail("HITHINK_BAD_RESPONSE")
            cached = (self._mono() + TICKER_CATALOG_TTL, entries, batch, received,
                      len(rows) == TICKER_CATALOG_LIMIT)
            self._catalog_cache = cached
            return cached

    @staticmethod
    def _search_candidates(rows):
        found = {}
        for row in rows:
            if not isinstance(row, dict) or row.get("asset_type") != "a-share":
                continue
            code, name = row.get("thscode"), row.get("name")
            if (not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}[.](?:SH|SZ)", code)
                    or row.get("ticker") != code[:6] or row.get("exchange") != code[-2:]
                    or row.get("currency") != "CNY" or not isinstance(name, str)
                    or not 1 <= len(name.strip()) <= 48 or any(
                        unicodedata.category(c)[0] == "C" for c in name
                    )):
                continue
            if code in found and found[code] != name.strip():
                _fail("HITHINK_BAD_RESPONSE")
            found[code] = name.strip()
        return found

    def quote(self, symbol):
        s = _symbol(symbol)
        rows, batch, received = self._fetch(QUOTE, {"thscodes":s})
        if not rows:
            _fail("HITHINK_NO_DATA")
        if (len(rows)!=1 or not isinstance(row:=rows[0],dict)
                or row.get("thscode")!=s):
            _fail("HITHINK_BAD_RESPONSE")
        if "last_price" not in row:
            _fail("HITHINK_BAD_RESPONSE")
        latest = row["last_price"]
        try:
            last = None if latest is None else format(_amount(latest, positive=True), "f")
        except ContractError:
            raise HiThinkError("HITHINK_BAD_RESPONSE") from None
        return {**_scope(s,"quote",batch,received), "last_price":last, "symbol_time":None,
                "quote_state":"no_quote" if last is None else "reported",
                "freshness":"unverified", "effective_available_at":None}

    def company(self, action, symbol):
        s = _symbol(symbol)
        if action in EVENT_PATHS:
            data, _, received = self._fetch(EVENT_PATHS[action], event_params(action, s))
            try:
                return normalize_event(action, s, data, received)
            except (ContractError, ValueError, TypeError, ArithmeticError):
                raise HiThinkError("HITHINK_BAD_RESPONSE") from None
        if action == "a_notices":
            rows, _, received = self._fetch(NOTICE, {
                "thscode": s, "ctime": "0", "limit": 12, "classify": "all",
            })
            if len(rows) > 12:
                _fail("HITHINK_BAD_RESPONSE")
            notices = {}
            local_day = received.astimezone(CST).date()
            for row in rows:
                if not isinstance(row, dict) or row.get("thscode", s) != s:
                    _fail("HITHINK_BAD_RESPONSE")
                ident, title, raw_day = (row.get(k) for k in ("seq", "title", "date"))
                if (not isinstance(ident, str) or not re.fullmatch(r"[0-9]{1,24}", ident)
                        or not isinstance(title, str) or not title.strip() or len(title) > 512
                        or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in title)):
                    _fail("HITHINK_BAD_RESPONSE")
                if raw_day is not None:
                    try:
                        if not isinstance(raw_day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_day):
                            _fail("HITHINK_BAD_RESPONSE")
                        if date.fromisoformat(raw_day) > local_day:
                            _fail("HITHINK_BAD_RESPONSE")
                    except ValueError:
                        _fail("HITHINK_BAD_RESPONSE")
                link = None
                if raw_day:
                    exact = f"news.10jqka.com.cn/field/sn/{raw_day.replace('-', '')}/{ident}.shtml"
                    if row.get("pc_url") in (f"https://{exact}", f"http://{exact}"):
                        link = f"https://{exact}"
                item = {"id": ident, "title": title.strip(), "published_on": raw_day, "url": link}
                if ident in notices and notices[ident] != item:
                    _fail("HITHINK_BAD_RESPONSE")
                notices[ident] = item
            return {**_scope(s, "notices", None, received),
                    "historical_as_of_verified": False, "items": list(notices.values())}
        path = STATEMENT_PATHS.get(action)
        if path is None:
            _fail("HITHINK_INVALID_SCOPE")
        period, limit = statement_request(action)
        rows, provider_period_end, received = self._fetch(path, {
            "thscode": s, "period": period, "limit": limit,
        })
        try:
            return normalize_statement(action, s, rows, provider_period_end, received)
        except (ContractError, ValueError, ArithmeticError):
            raise HiThinkError("HITHINK_BAD_RESPONSE") from None

    def daily(self, symbol, days=30):
        s = _symbol(symbol)
        if type(days) is not int or not 2<=days<=90:
            _fail("HITHINK_INVALID_SCOPE")
        today = self._clock().astimezone(CST).date()
        start = today-timedelta(days=days)
        def stamp(d):
            return (datetime.combine(d,time.min,CST)-EPOCH)//timedelta(milliseconds=1)
        rows, batch, received = self._fetch(DAILY, {"thscode":s,"interval":"1d",
                   "start":stamp(start),"end":stamp(today)-1,"adjust":"none"})
        if len(rows)>92:
            _fail("HITHINK_BAD_RESPONSE")
        found = {}
        try:
            for row in rows:
                if not isinstance(row,dict) or row.get("thscode",s)!=s or type(row.get("date_ms")) is not int:
                    _fail("HITHINK_BAD_RESPONSE")
                day = _ms(row["date_ms"]).astimezone(CST).date()
                if not start<=day<today:
                    continue
                fields = _values(*(row.get(k) for k in ("open_price","high_price","low_price",
                                   "close_price","volume","turnover")))
                if fields["volume"] != fields["volume"].to_integral_value():
                    _fail("HITHINK_BAD_RESPONSE")
                item = {k:format(v,"f") for k,v in fields.items()}
                item.update(trading_date=day.isoformat(), effective_available_at=None)
                if day in found and found[day]!=item:
                    _fail("HITHINK_BAD_RESPONSE")
                found[day]=item
        except ContractError:
            raise HiThinkError("HITHINK_BAD_RESPONSE") from None
        if not found:
            _fail("HITHINK_NO_DATA")
        return {**_scope(s,"daily",batch,received), "interval":"1d","adjust":"none",
                "quantity_unit":"share", "items":[found[key] for key in sorted(found)]}
