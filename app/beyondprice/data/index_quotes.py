"""Fixed, licensed HiThink A-share index quotes; independent of stock quotes."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from .exchange_calendar import coverage
from .hithink_live import HiThinkError, SOURCE, _iso
from .source_normalize import CST, EPOCH, ContractError, _amount, _ms

INDEX_SNAPSHOT = "/api/a-share-index/prices/snapshot"
INDEX_DAILY = "/api/a-share-index/prices/historical"
INDEX_SYMBOLS = {
    "000001.SH": ("sse_composite", "上证指数", "SSE Composite", "XSHG"),
    "000300.SH": ("csi_300", "沪深 300", "CSI 300", "XSHG"),
    "399006.SZ": ("chinext", "创业板指", "ChiNext Index", "XSHE"),
}


_TICKER_ALIASES = {"000001.SH": "1A0001", "000300.SH": "1B0300"}


def _fail(code="HITHINK_BAD_RESPONSE"):
    raise HiThinkError(code)


def _number(value, *, positive=False, signed=False):
    if value is None:
        return None
    try:
        if signed:
            if type(value) not in (int, str, Decimal) or len(str(value)) > 64:
                _fail()
            parsed = Decimal(value)
            magnitude = _amount(parsed.copy_abs())
            return format(-magnitude if parsed < 0 else magnitude, "f")
        return format(_amount(value, positive=positive), "f")
    except (ContractError, ArithmeticError):
        _fail()


def _identity(symbol):
    if type(symbol) is not str or symbol not in INDEX_SYMBOLS:
        _fail("HITHINK_INVALID_SCOPE")
    key, zh, en, venue = INDEX_SYMBOLS[symbol]
    return {"id": key, "thscode": symbol, "name": zh, "name_en": en, "venue": venue}


def _source(batch, now):
    return {"market": "CN_A_INDEX", "source": SOURCE, "synthetic": False,
            "provider_batch_at": batch, "received_at": _iso(now), "effective_available_at": None}


def index_snapshot(client):
    rows, batch, received = client._fetch(INDEX_SNAPSHOT, {"thscodes": ",".join(INDEX_SYMBOLS)})
    if len(rows) > len(INDEX_SYMBOLS):
        _fail()
    matching = {}
    for row in rows:
        if not isinstance(row, dict):
            _fail()
        symbol = row.get("thscode")
        if type(symbol) is not str or symbol not in INDEX_SYMBOLS or symbol in matching:
            _fail()
        if row.get("ticker") not in (None, symbol[:6], _TICKER_ALIASES.get(symbol)) or "last_price" not in row:
            _fail()
        last = _number(row["last_price"], positive=True)
        if not last:
            matching[symbol] = {"status": "unavailable"}
            continue
        matching[symbol] = {
            "status": "reported", "last_price": last,
            "price_change": _number(row.get("price_change"), signed=True),
            "price_change_ratio_pct": _number(row.get("price_change_ratio_pct"), signed=True),
            "prev_close": _number(row.get("prev_price"), positive=True),
            "volume": _number(row.get("volume")), "turnover": _number(row.get("turnover")),
        }
    return {**_source(batch, received), "kind": "index_snapshot", "freshness": "unverified",
            "items": [{**_identity(s), **matching.get(s, {"status": "unavailable"})}
                      for s in INDEX_SYMBOLS]}


def index_daily(client, symbol):
    identity = _identity(symbol)
    today = client._clock().astimezone(CST).date()
    start = today - timedelta(days=45)
    stamp = lambda day: (datetime.combine(day, time.min, CST) - EPOCH)//timedelta(milliseconds=1)
    rows, batch, received = client._fetch(INDEX_DAILY, {
        "thscode": symbol, "interval": "1d", "start": stamp(start), "end": stamp(today)-1,
    })
    if len(rows) > 46:
        _fail()
    items = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("thscode", symbol) != symbol or type(row.get("date_ms")) is not int:
            _fail()
        try:
            day = _ms(row["date_ms"]).astimezone(CST).date()
        except ContractError:
            _fail()
        if not start <= day < today:
            _fail()
        values = [_number(row.get(k), positive=True)
                  for k in ("open_price", "high_price", "low_price", "close_price")]
        if any(v is None for v in values):
            _fail()
        o, h, l, c = map(Decimal, values)
        if not l <= min(o, c) <= max(o, c) <= h:
            _fail()
        item = {"trading_date": day.isoformat(), **dict(zip(("open", "high", "low", "close"), values))}
        if day in items and items[day] != item:
            _fail()
        items[day] = item
    ordered = [items[day] for day in sorted(items)]
    return {**_source(batch, received), **identity, "kind": "index_daily", "interval": "1d",
            "items": ordered, "calendar_coverage": coverage(identity["venue"], ordered)}
