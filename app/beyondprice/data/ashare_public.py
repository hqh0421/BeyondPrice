"""Read-only, unauthenticated public A-share fallback adapters (stdlib only).

Used strictly as opt-in secondary sources behind licensed HiThink (and local
Galaxy / BaoStock standbys). Providers are tried in measured stability order
and never stitched together within a single series.

Internal unit contract:
- Prices: positive decimal strings in CNY
- Daily bars: unadjusted (adjust="none"), excluding current CST trading date
- Share volume: integer/decimal strings in shares (lot * 100 where applicable)
- No proxy env vars, no redirects, bounded response bytes, no payload logging
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
import http.client
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode

from .exchange_calendar import coverage, market_day
from .source_normalize import CST, UTC
from .ttl_cache import TTLCache, ttl_for

SOURCE_TENCENT = "Tencent Quote"
SOURCE_SINA = "Sina Finance"
SOURCE_EASTMONEY = "Eastmoney"

PUBLIC_SOURCES = frozenset((SOURCE_TENCENT, SOURCE_SINA, SOURCE_EASTMONEY))

# Measured stability & cross-source diversity order (primary -> last fallback).
QUOTE_ORDER = (SOURCE_TENCENT, SOURCE_SINA, SOURCE_EASTMONEY)
DAILY_ORDER = (SOURCE_TENCENT, SOURCE_SINA, SOURCE_EASTMONEY)
# Sina's compact index feed reports a different volume/turnover scope for
# 399006.SZ (ChiNext), so Eastmoney ranks ahead of Sina for index snapshots.
INDEX_SNAPSHOT_ORDER = (SOURCE_TENCENT, SOURCE_EASTMONEY, SOURCE_SINA)
INDEX_DAILY_ORDER = (SOURCE_TENCENT, SOURCE_SINA, SOURCE_EASTMONEY)

INDEX_META = {
    "000001.SH": ("sse_composite", "上证指数", "SSE Composite", "XSHG"),
    "000300.SH": ("csi_300", "沪深 300", "CSI 300", "XSHG"),
    "399006.SZ": ("chinext", "创业板指", "ChiNext Index", "XSHE"),
}

_ALLOWED_HOSTS = frozenset((
    "qt.gtimg.cn",
    "web.ifzq.gtimg.cn",
    "hq.sinajs.cn",
    "money.finance.sina.com.cn",
    "push2.eastmoney.com",
    "push2his.eastmoney.com",
))
_STOCK_RE = re.compile(r"[0-9]{6}\.(?:SH|SZ)")
_TENCENT_TIME_RE = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{2})")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TIMEOUT = 5.0
_MAX_BYTES = 256 * 1024
_DAILY_WINDOW_DAYS = 45
_COOLDOWN_SEC = 30.0
_UA = "Mozilla/5.0 (BeyondPrice/1.0)"


class PublicAShareError(RuntimeError):
    """Sanitized error code; never embeds URLs or upstream response bodies."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _dec(raw, *, positive: bool = False, signed: bool = False) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip()
    if not text or text in ("-", "--", "null", "None") or len(text) > 64:
        return None
    try:
        val = Decimal(text)
    except InvalidOperation:
        return None
    if not val.is_finite() or not -30 <= val.as_tuple().exponent <= 30 or val.adjusted() > 31:
        return None
    if not signed and val < 0:
        return None
    if positive and val <= 0:
        return None
    return format(val, "f")


def _mul(raw: str | None, factor: int) -> str | None:
    if raw is None:
        return None
    try:
        val = Decimal(raw) * factor
    except InvalidOperation:
        return None
    if not val.is_finite() or val < 0:
        return None
    return format(val, "f")


def _share_int(raw: str | None, factor: int = 1) -> str | None:
    if raw is None:
        return None
    try:
        val = Decimal(raw) * factor
    except InvalidOperation:
        return None
    if not val.is_finite() or val < 0:
        return None
    if val == val.to_integral_value():
        return format(val.quantize(Decimal("1")), "f")
    return format(val, "f")


def _ohlc_valid(o: str | None, h: str | None, lo: str | None, c: str | None) -> bool:
    if None in (o, h, lo, c):
        return False
    do, dh, dl, dc = map(Decimal, (o, h, lo, c))
    return dl <= min(do, dc) <= max(do, dc) <= dh and min(do, dh, dl, dc) > 0


def _prefix_symbol(symbol: str) -> str:
    digits, venue = symbol.split(".")
    return ("sh" if venue == "SH" else "sz") + digits


def _secid(symbol: str) -> str:
    digits, venue = symbol.split(".")
    return ("1." if venue == "SH" else "0.") + digits


def _validate_stock(symbol: str) -> str:
    if type(symbol) is not str or not _STOCK_RE.fullmatch(symbol):
        raise PublicAShareError("PUBLIC_ASHARE_INVALID_SCOPE")
    return "XSHG" if symbol.endswith(".SH") else "XSHE"


def _validate_index(symbol: str) -> tuple[str, str, str, str]:
    if type(symbol) is not str or symbol not in INDEX_META:
        raise PublicAShareError("PUBLIC_ASHARE_INVALID_SCOPE")
    return INDEX_META[symbol]


def _default_transport(host: str, path: str, headers: dict[str, str]) -> bytes:
    """Direct HTTPS GET with no proxy discovery, no redirects, bounded bytes."""
    if host not in _ALLOWED_HOSTS or not path.startswith("/"):
        raise PublicAShareError("PUBLIC_ASHARE_INVALID_SCOPE")
    conn = http.client.HTTPSConnection(host, timeout=_TIMEOUT)
    expires = monotonic() + _TIMEOUT
    try:
        conn.request("GET", path, headers={"User-Agent": _UA, "Accept": "*/*", **headers})
        resp = conn.getresponse()
        if resp.status == 429:
            raise PublicAShareError("PUBLIC_ASHARE_RATE_LIMIT")
        if resp.status != 200:
            raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
        size = resp.getheader("Content-Length")
        if size is not None and (not re.fullmatch(r"[0-9]{1,9}", size) or int(size) > _MAX_BYTES):
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        chunks, left = [], _MAX_BYTES + 1
        while left and (remaining := expires - monotonic()) > 0:
            if conn.sock is not None:
                conn.sock.settimeout(remaining)
            block = resp.read1(min(left, 16384))
            if not block:
                break
            chunks.append(block)
            left -= len(block)
        if monotonic() > expires:
            raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
        if not left:
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        return b"".join(chunks)
    except PublicAShareError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE") from None
    finally:
        conn.close()


def _parse_tencent_time(token: str, now: datetime) -> str | None:
    m = _TENCENT_TIME_RE.fullmatch(token.strip())
    if not m:
        return None
    try:
        dt = datetime(*map(int, m.groups()), tzinfo=CST)
    except ValueError:
        return None
    if dt > now.astimezone(CST) + timedelta(minutes=5):
        return None
    return _iso(dt)


def _parse_sina_time(day_str: str, clock_str: str, now: datetime) -> str | None:
    if not _DATE_RE.fullmatch(day_str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}", clock_str):
        return None
    try:
        dt = datetime.fromisoformat(f"{day_str}T{clock_str}").replace(tzinfo=CST)
    except ValueError:
        return None
    if dt > now.astimezone(CST) + timedelta(minutes=5):
        return None
    return _iso(dt)


def _parse_unix_time(raw, now: datetime) -> str | None:
    if type(raw) not in (int, float) or isinstance(raw, bool):
        return None
    if not 1_000_000_000 <= raw <= 4_102_444_800:
        return None
    dt = datetime.fromtimestamp(int(raw), tz=UTC)
    if dt > now.astimezone(UTC) + timedelta(minutes=5):
        return None
    return _iso(dt)


def _parse_quote_lines(raw: bytes, encoding: str = "gbk") -> dict[str, str]:
    text = raw.decode(encoding, errors="replace")
    out: dict[str, str] = {}
    for entry in text.split(";"):
        entry = entry.strip()
        if "=" not in entry:
            continue
        left, _, right = entry.partition("=")
        key = left.strip().removeprefix("var hq_str_").removeprefix("v_")
        value = right.strip()
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            out[key] = value[1:-1]
    return out


def _no_dupe(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        result[key] = value
    return result


def _json_loads(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dupe)
    except (UnicodeError, ValueError, RecursionError):
        raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE") from None


def _build_daily_rows(indexed: dict[date, dict], venue: str, today: date, start: date) -> list[dict]:
    rows = []
    for day in sorted(indexed):
        if not start <= day < today:
            continue
        if market_day(venue, day) == "scheduled_closed":
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        rows.append(indexed[day])
    if not rows:
        raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
    return rows


def _make_daily_record(source: str, symbol: str, venue: str, rows: list[dict], now: datetime) -> dict:
    return {
        "synthetic": False,
        "source": source,
        "market": "CN_A",
        "instrument_id": symbol,
        "venue": venue,
        "currency": "CNY",
        "kind": "daily",
        "interval": "1d",
        "adjust": "none",
        "quantity_unit": "share",
        "provider_batch_at": None,
        "received_at": _iso(now),
        "effective_available_at": None,
        "items": rows,
    }


def _make_index_daily_record(source: str, symbol: str, rows: list[dict], now: datetime) -> dict:
    key, zh, en, venue = INDEX_META[symbol]
    return {
        "market": "CN_A_INDEX",
        "source": source,
        "synthetic": False,
        "provider_batch_at": None,
        "received_at": _iso(now),
        "effective_available_at": None,
        "id": key,
        "thscode": symbol,
        "name": zh,
        "name_en": en,
        "venue": venue,
        "kind": "index_daily",
        "interval": "1d",
        "items": rows,
        "calendar_coverage": coverage(venue, rows),
    }


def _make_quote_record(source: str, symbol: str, venue: str, price: str,
                       symbol_time: str | None, now: datetime) -> dict:
    return {
        "synthetic": False,
        "source": source,
        "market": "CN_A",
        "venue": venue,
        "currency": "CNY",
        "kind": "quote",
        "instrument_id": symbol,
        "last_price": price,
        "symbol_time": symbol_time,
        "received_at": _iso(now),
        "provider_batch_at": symbol_time,
        "quote_state": "reported",
        "freshness": "source_timestamp_validated" if symbol_time else "unverified",
        "effective_available_at": None,
    }


def _make_index_snapshot(source: str, matching: dict[str, dict], batch_at: str | None, now: datetime) -> dict:
    items = []
    for symbol, (key, zh, en, venue) in INDEX_META.items():
        base = {"id": key, "thscode": symbol, "name": zh, "name_en": en, "venue": venue}
        items.append({**base, **matching.get(symbol, {"status": "unavailable"})})
    if not any(item["status"] == "reported" for item in items):
        raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
    return {
        "market": "CN_A_INDEX",
        "source": source,
        "synthetic": False,
        "provider_batch_at": batch_at,
        "received_at": _iso(now),
        "effective_available_at": None,
        "kind": "index_snapshot",
        "freshness": "unverified",
        "items": items,
    }


class ASharePublicFallback:
    """Multi-vendor public fallback chain with per-vendor failure cooldown."""

    def __init__(self, *, transport=_default_transport,
                 clock=lambda: datetime.now(UTC), mono=monotonic,
                 cooldown_sec: float = _COOLDOWN_SEC, cache=None):
        self._transport = transport
        self._clock = clock
        self._mono = mono
        self._cooldown_sec = cooldown_sec
        self._cache = cache if cache is not None else (TTLCache() if transport is _default_transport else None)
        self._cooldown_until: dict[str, float] = {}
        self._lock = Lock()

    def _cached(self, key: tuple, category: str, loader):
        if self._cache is not None:
            hit = self._cache.get(key)
            if hit is not None:
                return dict(hit)
        value = loader()
        if self._cache is not None and isinstance(value, dict):
            self._cache.set(key, value, ttl_for(category, self._clock()))
        return value

    def _is_cooling(self, source: str) -> bool:
        with self._lock:
            return self._mono() < self._cooldown_until.get(source, 0.0)

    def _mark_failed(self, source: str, code: str) -> None:
        wait = self._cooldown_sec * 2 if code == "PUBLIC_ASHARE_RATE_LIMIT" else self._cooldown_sec
        with self._lock:
            self._cooldown_until[source] = self._mono() + wait

    def _mark_ok(self, source: str) -> None:
        with self._lock:
            self._cooldown_until.pop(source, None)

    def health(self) -> dict[str, dict]:
        now = self._mono()
        with self._lock:
            return {
                src: {
                    "cooling": now < self._cooldown_until.get(src, 0.0),
                    "cooldown_remaining_s": max(0, int(self._cooldown_until.get(src, 0.0) - now)),
                }
                for src in QUOTE_ORDER
            }

    def _try_order(self, order: tuple[str, ...], handlers: dict):
        # Skip cooling sources first; if every source is cooling, probe in order anyway.
        active = [s for s in order if not self._is_cooling(s)] or list(order)
        last_err: str | None = None
        for source in active:
            try:
                result = handlers[source]()
                self._mark_ok(source)
                return result
            except PublicAShareError as exc:
                self._mark_failed(source, exc.code)
                last_err = exc.code
            except (ValueError, TypeError, AttributeError, ArithmeticError, IndexError):
                last_err = "PUBLIC_ASHARE_BAD_RESPONSE"
                self._mark_failed(source, last_err)
        raise PublicAShareError(last_err or "PUBLIC_ASHARE_UNAVAILABLE")

    # ---- Individual stock quote ----

    def quote(self, symbol: str) -> dict:
        venue = _validate_stock(symbol)
        return self._cached(("pub", "quote", symbol), "quote", lambda: self._try_order(QUOTE_ORDER, {
            SOURCE_TENCENT: lambda: self._tencent_quote(symbol, venue),
            SOURCE_SINA: lambda: self._sina_quote(symbol, venue),
            SOURCE_EASTMONEY: lambda: self._eastmoney_quote(symbol, venue),
        }))

    def _tencent_quote(self, symbol: str, venue: str) -> dict:
        pref = _prefix_symbol(symbol)
        raw = self._transport("qt.gtimg.cn", f"/q={pref}", {"Referer": "https://gu.qq.com/"})
        now = self._clock()
        payload = _parse_quote_lines(raw).get(pref, "")
        parts = payload.split("~")
        if len(parts) < 35 or parts[2].strip() != symbol[:6]:
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        price = _dec(parts[3], positive=True)
        if not price:
            raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
        return _make_quote_record(SOURCE_TENCENT, symbol, venue, price,
                                  _parse_tencent_time(parts[30], now), now)

    def _sina_quote(self, symbol: str, venue: str) -> dict:
        pref = _prefix_symbol(symbol)
        raw = self._transport("hq.sinajs.cn", f"/list={pref}",
                              {"Referer": "https://finance.sina.com.cn/"})
        now = self._clock()
        payload = _parse_quote_lines(raw).get(pref, "")
        parts = payload.split(",")
        if len(parts) < 32:
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        price = _dec(parts[3], positive=True)
        if not price:
            raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
        return _make_quote_record(SOURCE_SINA, symbol, venue, price,
                                  _parse_sina_time(parts[30].strip(), parts[31].strip(), now), now)

    def _eastmoney_quote(self, symbol: str, venue: str) -> dict:
        query = urlencode({
            "secid": _secid(symbol), "fltt": "2",
            "fields": "f43,f57,f58,f60,f47,f48,f86",
        })
        raw = self._transport("push2.eastmoney.com", f"/api/qt/stock/get?{query}",
                              {"Referer": "https://quote.eastmoney.com/"})
        now = self._clock()
        body = _json_loads(raw)
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or str(data.get("f57") or "") != symbol[:6]:
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        price = _dec(data.get("f43"), positive=True)
        if not price:
            raise PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE")
        return _make_quote_record(SOURCE_EASTMONEY, symbol, venue, price,
                                  _parse_unix_time(data.get("f86"), now), now)

    # ---- Individual stock unadjusted daily bars ----

    def daily(self, symbol: str, *, window_days: int | None = None) -> dict:
        venue = _validate_stock(symbol)
        span = max(30, min(400, int(window_days))) if window_days is not None else _DAILY_WINDOW_DAYS
        return self._cached(("pub", "daily", symbol, span), "daily", lambda: self._try_order(DAILY_ORDER, {
            SOURCE_TENCENT: lambda: self._tencent_daily(symbol, venue, is_index=False, window_days=span),
            SOURCE_SINA: lambda: self._sina_daily(symbol, venue, is_index=False, window_days=span),
            SOURCE_EASTMONEY: lambda: self._eastmoney_daily(symbol, venue, is_index=False, window_days=span),
        }))

    # ---- Representative A-share index quotes & daily bars ----

    def index_snapshot(self) -> dict:
        return self._cached(("pub", "index_snapshot"), "index_snapshot", lambda: self._try_order(INDEX_SNAPSHOT_ORDER, {
            SOURCE_TENCENT: self._tencent_index_snapshot,
            SOURCE_EASTMONEY: self._eastmoney_index_snapshot,
            SOURCE_SINA: self._sina_index_snapshot,
        }))

    def index_daily(self, symbol: str) -> dict:
        _, _, _, venue = _validate_index(symbol)
        return self._cached(("pub", "index_daily", symbol), "index_daily", lambda: self._try_order(INDEX_DAILY_ORDER, {
            SOURCE_TENCENT: lambda: self._tencent_daily(symbol, venue, is_index=True),
            SOURCE_SINA: lambda: self._sina_daily(symbol, venue, is_index=True),
            SOURCE_EASTMONEY: lambda: self._eastmoney_daily(symbol, venue, is_index=True),
        }))

    def _tencent_index_snapshot(self) -> dict:
        prefs = {s: _prefix_symbol(s) for s in INDEX_META}
        raw = self._transport("qt.gtimg.cn", f"/q={','.join(prefs.values())}",
                              {"Referer": "https://gu.qq.com/"})
        now = self._clock()
        lines = _parse_quote_lines(raw)
        matching: dict[str, dict] = {}
        latest_time: str | None = None
        for symbol, pref in prefs.items():
            parts = lines.get(pref, "").split("~")
            if len(parts) < 38 or parts[2].strip() != symbol[:6]:
                continue
            price = _dec(parts[3], positive=True)
            if not price:
                continue
            stamp = _parse_tencent_time(parts[30], now)
            if stamp and (latest_time is None or stamp > latest_time):
                latest_time = stamp
            matching[symbol] = {
                "status": "reported",
                "last_price": price,
                "price_change": _dec(parts[31], signed=True),
                "price_change_ratio_pct": _dec(parts[32], signed=True),
                "prev_close": _dec(parts[4], positive=True),
                "volume": _share_int(_dec(parts[6]), 100),      # lot -> share
                "turnover": _mul(_dec(parts[37]), 10000),       # 万元 -> 元
            }
        return _make_index_snapshot(SOURCE_TENCENT, matching, latest_time, now)

    def _eastmoney_index_snapshot(self) -> dict:
        secids = {s: _secid(s) for s in INDEX_META}
        query = urlencode({
            "fltt": "2",
            "secids": ",".join(secids.values()),
            "fields": "f2,f3,f4,f5,f6,f12,f13,f18,f124",
        })
        raw = self._transport("push2.eastmoney.com", f"/api/qt/ulist.np/get?{query}",
                              {"Referer": "https://quote.eastmoney.com/"})
        now = self._clock()
        body = _json_loads(raw)
        diff = (body.get("data") or {}).get("diff") if isinstance(body, dict) else None
        if not isinstance(diff, list):
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        by_key = {f"{r.get('f13')}.{r.get('f12')}": r for r in diff if isinstance(r, dict)}
        matching: dict[str, dict] = {}
        latest_time: str | None = None
        for symbol, sid in secids.items():
            row = by_key.get(sid)
            if not row:
                continue
            price = _dec(row.get("f2"), positive=True)
            if not price:
                continue
            stamp = _parse_unix_time(row.get("f124"), now)
            if stamp and (latest_time is None or stamp > latest_time):
                latest_time = stamp
            matching[symbol] = {
                "status": "reported",
                "last_price": price,
                "price_change": _dec(row.get("f4"), signed=True),
                "price_change_ratio_pct": _dec(row.get("f3"), signed=True),
                "prev_close": _dec(row.get("f18"), positive=True),
                "volume": _share_int(_dec(row.get("f5")), 100),  # lot -> share
                "turnover": _dec(row.get("f6")),                 # 元
            }
        return _make_index_snapshot(SOURCE_EASTMONEY, matching, latest_time, now)

    def _sina_index_snapshot(self) -> dict:
        prefs = {s: f"s_{_prefix_symbol(s)}" for s in INDEX_META}
        raw = self._transport("hq.sinajs.cn", f"/list={','.join(prefs.values())}",
                              {"Referer": "https://finance.sina.com.cn/"})
        now = self._clock()
        lines = _parse_quote_lines(raw)
        matching: dict[str, dict] = {}
        for symbol, pref in prefs.items():
            parts = lines.get(pref, "").split(",")
            if len(parts) < 6:
                continue
            price = _dec(parts[1], positive=True)
            if not price:
                continue
            # Measured: Sina's compact ChiNext (399006.SZ) feed omits non-index
            # components in volume/turnover, so leave those fields null.
            is_chinext = symbol == "399006.SZ"
            matching[symbol] = {
                "status": "reported",
                "last_price": price,
                "price_change": _dec(parts[2], signed=True),
                "price_change_ratio_pct": _dec(parts[3], signed=True),
                "prev_close": None,
                "volume": None if is_chinext else _share_int(_dec(parts[4]), 10000),
                "turnover": None if is_chinext else _mul(_dec(parts[5]), 10000),
            }
        return _make_index_snapshot(SOURCE_SINA, matching, None, now)

    def _tencent_daily(self, symbol: str, venue: str, *, is_index: bool, window_days: int | None = None) -> dict:
        pref = _prefix_symbol(symbol)
        span = int(window_days) if window_days is not None else _DAILY_WINDOW_DAYS
        # Trailing empty adjustment flag requests raw unadjusted bars ("day").
        query = urlencode({"param": f"{pref},day,,,{span},"})
        raw = self._transport("web.ifzq.gtimg.cn", f"/appstock/app/fqkline/get?{query}",
                              {"Referer": "https://gu.qq.com/"})
        now = self._clock()
        today = now.astimezone(CST).date()
        start = today - timedelta(days=span * 2)
        body = _json_loads(raw)
        node = ((body.get("data") or {}).get(pref) or {}) if isinstance(body, dict) else {}
        bars = node.get("day") if isinstance(node, dict) else None
        if not isinstance(bars, list):
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        indexed: dict[date, dict] = {}
        for row in bars:
            # Tencent appends an optional dividend dict as element [6].
            if not isinstance(row, list) or len(row) < 6:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            day_str = row[0]
            if type(day_str) is not str or not _DATE_RE.fullmatch(day_str):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            d = date.fromisoformat(day_str)
            o, c, h, lo = _dec(row[1], positive=True), _dec(row[2], positive=True), _dec(row[3], positive=True), _dec(row[4], positive=True)
            if not _ohlc_valid(o, h, lo, c):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            vol = _share_int(_dec(row[5]), 100)  # lot -> share
            if vol is None:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            if is_index:
                item = {"trading_date": day_str, "open": o, "high": h, "low": lo, "close": c}
            else:
                item = {"trading_date": day_str, "open": o, "high": h, "low": lo, "close": c,
                        "volume": vol, "turnover": None, "effective_available_at": None}
            if d in indexed:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            indexed[d] = item
        rows = _build_daily_rows(indexed, venue, today, start)
        return (_make_index_daily_record(SOURCE_TENCENT, symbol, rows, now) if is_index
                else _make_daily_record(SOURCE_TENCENT, symbol, venue, rows, now))

    def _sina_daily(self, symbol: str, venue: str, *, is_index: bool, window_days: int | None = None) -> dict:
        pref = _prefix_symbol(symbol)
        span = int(window_days) if window_days is not None else _DAILY_WINDOW_DAYS
        query = urlencode({"symbol": pref, "scale": "240", "ma": "no", "datalen": str(span)})
        raw = self._transport(
            "money.finance.sina.com.cn",
            f"/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?{query}",
            {"Referer": "https://finance.sina.com.cn/"},
        )
        now = self._clock()
        today = now.astimezone(CST).date()
        start = today - timedelta(days=span * 2)
        bars = _json_loads(raw)
        if not isinstance(bars, list):
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        indexed: dict[date, dict] = {}
        for row in bars:
            if not isinstance(row, dict):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            day_str = row.get("day")
            if type(day_str) is not str or not _DATE_RE.fullmatch(day_str):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            d = date.fromisoformat(day_str)
            o, h, lo, c = (_dec(row.get(k), positive=True) for k in ("open", "high", "low", "close"))
            if not _ohlc_valid(o, h, lo, c):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            vol = _share_int(_dec(row.get("volume")), 1)  # native share unit
            if vol is None:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            if is_index:
                item = {"trading_date": day_str, "open": o, "high": h, "low": lo, "close": c}
            else:
                item = {"trading_date": day_str, "open": o, "high": h, "low": lo, "close": c,
                        "volume": vol, "turnover": None, "effective_available_at": None}
            if d in indexed:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            indexed[d] = item
        rows = _build_daily_rows(indexed, venue, today, start)
        return (_make_index_daily_record(SOURCE_SINA, symbol, rows, now) if is_index
                else _make_daily_record(SOURCE_SINA, symbol, venue, rows, now))

    def _eastmoney_daily(self, symbol: str, venue: str, *, is_index: bool, window_days: int | None = None) -> dict:
        span = int(window_days) if window_days is not None else _DAILY_WINDOW_DAYS
        query = urlencode({
            "secid": _secid(symbol),
            "klt": "101",
            "fqt": "0",  # strictly unadjusted
            "lmt": str(span),
            "end": "20500101",
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57",
        })
        raw = self._transport("push2his.eastmoney.com", f"/api/qt/stock/kline/get?{query}",
                              {"Referer": "https://quote.eastmoney.com/"})
        now = self._clock()
        today = now.astimezone(CST).date()
        start = today - timedelta(days=span * 2)
        body = _json_loads(raw)
        data = body.get("data") if isinstance(body, dict) else None
        klines = data.get("klines") if isinstance(data, dict) else None
        if not isinstance(klines, list) or str(data.get("code") or "") != symbol[:6]:
            raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
        indexed: dict[date, dict] = {}
        for line in klines:
            if type(line) is not str:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            parts = line.split(",")
            if len(parts) < 7 or not _DATE_RE.fullmatch(parts[0]):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            day_str = parts[0]
            d = date.fromisoformat(day_str)
            o, c, h, lo = _dec(parts[1], positive=True), _dec(parts[2], positive=True), _dec(parts[3], positive=True), _dec(parts[4], positive=True)
            if not _ohlc_valid(o, h, lo, c):
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            vol = _share_int(_dec(parts[5]), 100)  # lot -> share
            turnover = _dec(parts[6])              # CNY
            if vol is None:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            if is_index:
                item = {"trading_date": day_str, "open": o, "high": h, "low": lo, "close": c}
            else:
                item = {"trading_date": day_str, "open": o, "high": h, "low": lo, "close": c,
                        "volume": vol, "turnover": turnover, "effective_available_at": None}
            if d in indexed:
                raise PublicAShareError("PUBLIC_ASHARE_BAD_RESPONSE")
            indexed[d] = item
        rows = _build_daily_rows(indexed, venue, today, start)
        return (_make_index_daily_record(SOURCE_EASTMONEY, symbol, rows, now) if is_index
                else _make_daily_record(SOURCE_EASTMONEY, symbol, venue, rows, now))


def source_order() -> dict[str, list[str]]:
    """Expose the full A-share stability ordering for status & UI inspection."""
    return {
        "a_quote": ["HiThink Financial-API", "Galaxy AmazingData", *QUOTE_ORDER],
        "a_daily": ["HiThink Financial-API", "BaoStock", *DAILY_ORDER],
        "index_snapshot": ["HiThink Financial-API", *INDEX_SNAPSHOT_ORDER],
        "index_daily": ["HiThink Financial-API", *INDEX_DAILY_ORDER],
    }
