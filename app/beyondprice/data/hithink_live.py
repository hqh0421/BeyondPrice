"""Read-only HiThink Financial-API. Never logs secrets or upstream content."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import http.client
import json
from threading import Lock
import re
from time import monotonic
from urllib.parse import urlencode

from .source_normalize import CST, UTC, EPOCH, ContractError, _ms, _values, _amount

HOST = "fuyao.aicubes.cn"
QUOTE = "/api/a-share/prices/snapshot"
DAILY = "/api/a-share/prices/historical"
SOURCE = "HiThink Financial-API"
MAX_BYTES = 256 * 1024
TIMEOUT = 5


class HiThinkError(RuntimeError):
    def __init__(self, code, retry_after=None):
        self.code, self.retry_after = code, retry_after
        super().__init__(code)


def _fail(code):
    raise HiThinkError(code)


def _wire(path, params, key):
    if path not in (QUOTE, DAILY):
        _fail("HITHINK_INVALID_SCOPE")
    conn = http.client.HTTPSConnection(HOST, timeout=TIMEOUT)
    expires = monotonic() + TIMEOUT
    try:
        conn.request("GET", path + "?" + urlencode(params),
                     headers={"Accept":"application/json", "X-api-key":key})
        response = conn.getresponse()
        if response.status != 200:
            return response.status, response.getheader("Retry-After"), b""
        size = response.getheader("Content-Length")
        if size is not None and (not re.fullmatch(r"[0-9]{1,9}", size) or int(size)>MAX_BYTES):
            _fail("HITHINK_BAD_RESPONSE")
        chunks, left = [], MAX_BYTES + 1
        while left and (remaining := expires - monotonic()) > 0:
            if conn.sock is not None:
                conn.sock.settimeout(remaining)
            block = response.read1(min(left, 16384))
            if not block:
                break
            chunks.append(block)
            left -= len(block)
        if not left or monotonic() > expires:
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


class HiThinkClient:
    """Use one shared instance per configured provider; serial fail-fast rate guard."""
    def __init__(self, key, *, transport=_wire, clock=lambda: datetime.now(UTC), mono=monotonic):
        if (not isinstance(key,str) or not 1<=len(key)<=512
                or any(ord(c)<33 or ord(c)>126 for c in key)):
            _fail("HITHINK_NOT_CONFIGURED")
        self._key, self._transport, self._clock, self._mono = key, transport, clock, mono
        self._lock, self._next = Lock(), 0

    def _fetch(self, path, params):
        if not self._lock.acquire(blocking=False):
            raise HiThinkError("HITHINK_RATE_LIMIT", 1)
        try:
            now = self._mono()
            if now < self._next:
                raise HiThinkError("HITHINK_RATE_LIMIT", max(1, int(self._next-now+0.999)))
            self._next = now + 1
            status, delay, raw = self._transport(path, params, self._key)
            if status == 429:
                self._cooldown(delay)
            if status in (401,403):
                _fail("HITHINK_NOT_AUTHORIZED")
            if status == 408 or (type(status) is int and 500 <= status <= 599):
                _fail("HITHINK_UNAVAILABLE")
            if status != 200:
                _fail("HITHINK_UPSTREAM_REJECTED")
            if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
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
            if envelope["code"] != 0:
                _fail("HITHINK_UPSTREAM_REJECTED")
            data = envelope.get("data")
            if not isinstance(data,dict) or not isinstance(data.get("item"),list):
                _fail("HITHINK_BAD_RESPONSE")
            received = self._clock().astimezone(UTC)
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
            return data["item"], batch, received
        finally:
            self._lock.release()

    def _cooldown(self, delay):
        seconds = (max(5, min(3600, int(delay))) if isinstance(delay,str)
                   and re.fullmatch(r"[0-9]{1,8}",delay) else 60)
        self._next = self._mono()+seconds
        raise HiThinkError("HITHINK_RATE_LIMIT", seconds)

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
