"""Explicitly opted-in, unauthenticated OKX BTC-USDT spot candles."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.client import HTTPSConnection, HTTPException
import json
import re
from threading import Lock
from time import monotonic

HOST = "openapi.okx.com"
PATH = "/api/v5/market/candles?instId=BTC-USDT&bar=1H&limit=49"
HISTORY_PATH = "/api/v5/market/history-candles?instId=BTC-USDT&bar=1H&limit=49"
CAP = 128 * 1024
UTC = timezone.utc
HOUR = timedelta(hours=1)
_DEC = re.compile(r"[0-9]{1,18}(?:\.[0-9]{1,16})?")


class OKXPublicError(Exception):
    """Stable sanitized error; never contains a URL or upstream body."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _iso(at):
    return at.isoformat(timespec="seconds").replace("+00:00", "Z")


def _amount(value, *, positive=False):
    if type(value) is not str or not _DEC.fullmatch(value):
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    if positive and Decimal(value) <= 0:
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    return value


def parse_candles(raw, received_at):
    """Validate provider-owned response without reading any files or keys."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= CAP:
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    if not isinstance(received_at, datetime) or received_at.tzinfo is None:
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    now = received_at.astimezone(UTC)
    try:
        payload = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        raise OKXPublicError("LIVE_PROVIDER_INVALID") from None
    if type(payload) is not dict:
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    if payload.get("code") in ("50011", "50040"):
        raise OKXPublicError("LIVE_PROVIDER_LIMITED")
    if payload.get("code") != "0":
        raise OKXPublicError("LIVE_PROVIDER_REJECTED")
    rows = payload.get("data")
    if type(rows) is not list or not 0 < len(rows) <= 49:
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    indexed = {}
    omitted = 0
    for row in rows:
        if type(row) is not list or len(row) != 9 or any(type(field) is not str for field in row):
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        stamp, o, h, lo, c, volume, alternate, turnover, closed = row
        if re.fullmatch(r"[1-9][0-9]{12}", stamp) is None or closed not in ("0", "1"):
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        ms = int(stamp)
        if ms % 3_600_000:
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        start = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=ms)
        end = start + HOUR
        if start > now + timedelta(seconds=15):
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        for price in (o, h, lo, c):
            _amount(price, positive=True)
        for quantity in (volume, alternate, turnover):
            _amount(quantity)
        if not Decimal(lo) <= min(Decimal(o), Decimal(c)) <= max(Decimal(o), Decimal(c)) <= Decimal(h):
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        if closed == "0":
            omitted += 1
            continue
        if end > now:
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        parsed = {"bar_start_at": _iso(start), "bar_end_at": _iso(end),
                  "effective_available_at": None, "confirmation": "1",
                  "open": o, "high": h, "low": lo, "close": c,
                  "volume_btc": volume, "turnover_usdt": turnover}
        if start in indexed and indexed[start][1] != tuple(row):
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        indexed[start] = (parsed, tuple(row))
    if not indexed:
        raise OKXPublicError("LIVE_PROVIDER_NO_CLOSED_BARS")
    times = sorted(indexed)
    gaps = [{"after": _iso(a + HOUR), "before": _iso(b)}
            for a, b in zip(times, times[1:]) if b - a != HOUR]
    last = times[-1] + HOUR
    return {
        "synthetic": False, "source": "OKX_PUBLIC", "venue": "OKX", "product": "SPOT",
        "instrument": "BTC-USDT", "interval": "1H", "currency": "USDT",
        "retrieved_at": _iso(now), "latest_closed_at": _iso(last),
        "freshness": "stale" if now - last >= timedelta(minutes=75) else "fresh",
        "gaps": gaps, "open_bars_excluded": omitted,
        "bars": [indexed[t][0] for t in times],
    }


def _request(path=PATH):
    if path not in (PATH, HISTORY_PATH):
        raise OKXPublicError("LIVE_PROVIDER_INVALID")
    # Standard verified TLS. No proxy discovery, redirects, signing or secrets.
    conn = HTTPSConnection(HOST, timeout=5)
    try:
        conn.request("GET", path, headers={"Accept": "application/json", "Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status == 429:
            raise OKXPublicError("LIVE_PROVIDER_LIMITED")
        if 300 <= response.status < 500:
            raise OKXPublicError("LIVE_PROVIDER_REJECTED")
        if response.status != 200:
            raise OKXPublicError("LIVE_PROVIDER_UNAVAILABLE")
        if response.headers.get_content_type() != "application/json":
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        raw = response.read(CAP + 1)
        if len(raw) > CAP:
            raise OKXPublicError("LIVE_PROVIDER_INVALID")
        return raw
    except (OSError, HTTPException):
        raise OKXPublicError("LIVE_PROVIDER_UNAVAILABLE") from None
    finally:
        conn.close()


class OKXPublicMarket:
    """One request per cache interval; stale/failed data is never faked."""
    def __init__(self, *, fetch=_request, fetch_history=None, utc_now=lambda: datetime.now(UTC), clock=monotonic):
        # Explicit custom transport never falls through to default networking.
        self._history = (lambda: _request(HISTORY_PATH)) if fetch is _request and fetch_history is None else fetch_history
        self._fetch = fetch
        self._now = utc_now
        self._clock = clock
        self._lock = Lock()
        self._next = 0
        self._record = None
        self._error = None

    def spot_1h(self):
        with self._lock:
            if self._clock() < self._next:
                if self._error:
                    raise OKXPublicError(self._error)
                return self._record
            try:
                try:
                    self._record = {**parse_candles(self._fetch(), self._now()), "provider_endpoint": "candles"}
                except OKXPublicError as primary:
                    if primary.code != "LIVE_PROVIDER_UNAVAILABLE" or self._history is None:
                        raise
                    recent = parse_candles(self._history(), self._now())
                    if recent["freshness"] != "fresh":
                        raise primary from None
                    self._record = {**recent, "provider_endpoint": "history-candles"}
            except OKXPublicError as exc:
                self._record = None
                self._error = exc.code
                self._next = self._clock() + 30
                raise
            self._error = None
            self._next = self._clock() + 10
            return self._record
