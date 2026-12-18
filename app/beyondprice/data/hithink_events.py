"""Read-only, single-instrument projections for two HiThink event feeds.

The issuer-news request binds the instrument: the documented items need not
repeat it. The market-wide dragon-tiger feed is filtered to the exact ticker
and never becomes a market-wide response. Neither is a primary filing or a
historical point-in-time series.
"""
from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation
import re
from types import MappingProxyType

from .exchange_calendar import market_day
from .source_normalize import CST, UTC, ContractError, _instant, _ms

EVENT_PATHS = MappingProxyType({
    "a_dragon_tiger": "/api/a-share/special-data/dragon-tiger-list",
    "a_stock_news": "/api/news/stock/timeline-list",
})
EVENT_ROW_KEYS = MappingProxyType({
    EVENT_PATHS["a_dragon_tiger"]: "stock_items",
    EVENT_PATHS["a_stock_news"]: "items",
})
NEWS_LIMIT = 12
_MAX_BOARD_ROWS = 1024
_SYMBOL = re.compile(r"[0-9]{6}\.(?:SH|SZ)")
_BOARD_SYMBOL = re.compile(r"[0-9]{6}\.(?:SH|SZ|BJ)")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", re.ASCII)
_NUMERIC_NEWS_ID = re.compile(r"(?:[0-9]{1,4}_)?([0-9]{1,32})")
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,2})?")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_LINK = re.compile(r"https://news\.10jqka\.com\.cn/([0-9]{8})/c([0-9]{1,32})\.shtml")


def _scope(action, symbol):
    if (type(action) is not str or action not in EVENT_PATHS
            or type(symbol) is not str or not _SYMBOL.fullmatch(symbol)):
        raise ContractError("INVALID_EVENT_SCOPE")


def event_params(action, symbol):
    """Return only one bounded default feed request. Never expose news cursors."""
    _scope(action, symbol)
    if action == "a_dragon_tiger":
        return {"board_type": "all"}
    return {"thscode": symbol, "offset": "first", "size": NEWS_LIMIT}


def _iso(instant):
    return instant.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _date(value):
    if type(value) is not str or not _DAY.fullmatch(value):
        raise ContractError("INVALID_EVENT_DATE")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ContractError("INVALID_EVENT_DATE") from None


def _text(value, cap, required=False):
    if not required and (value is None or value == ""):
        return None
    if (type(value) is not str or len(value) > cap
            or any(ord(c) < 32 or 127 <= ord(c) < 160 or 0xD800 <= ord(c) <= 0xDFFF
                   for c in value)):
        raise ContractError("INVALID_EVENT_TEXT")
    text = value.strip()
    if not text and required:
        raise ContractError("INVALID_EVENT_TEXT")
    # Plain text; the UI must still escape the regular content on rendering.
    return text or None


def _decimal(value, *, nonnegative=False):
    if value is None:
        return None
    if type(value) not in (int, str, Decimal):
        raise ContractError("INVALID_EVENT_NUMBER")
    if type(value) is int and value.bit_length() > 96:
        raise ContractError("INVALID_EVENT_NUMBER")
    raw = str(value)
    if len(raw) > 56 or not _NUMBER.fullmatch(raw):
        raise ContractError("INVALID_EVENT_NUMBER")
    try:
        number = Decimal(raw)
    except InvalidOperation:
        raise ContractError("INVALID_EVENT_NUMBER") from None
    if (not number.is_finite() or abs(number.adjusted()) > 24
            or abs(number.as_tuple().exponent) > 18 or nonnegative and number < 0):
        raise ContractError("INVALID_EVENT_NUMBER")
    if not number:
        return "0"
    plain = format(number, "f")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain


def _insert(items, key, value):
    if key in items and items[key] != value:
        raise ContractError("CONFLICTING_EVENT")
    items[key] = value


def _board(data, symbol, venue, received):
    local = received.astimezone(CST)
    day = _date(data.get("trade_date"))
    if (day > local.date() or local.date() - day > timedelta(days=366)
            or day == local.date() and local.time() < time(15)
            or day.weekday() > 4 or market_day(venue, day) == "scheduled_closed"):
        raise ContractError("INVALID_EVENT_DATE")
    values = data.get("stock_items")
    if (data.get("board_type") != "all" or type(values) is not list
            or len(values) > _MAX_BOARD_ROWS):
        raise ContractError("INVALID_EVENT_ENVELOPE")
    items = {}
    for row in values:
        if type(row) is not dict:
            raise ContractError("INVALID_EVENT_ROW")
        code = row.get("thscode")
        if type(code) is not str or not _BOARD_SYMBOL.fullmatch(code):
            raise ContractError("INVALID_EVENT_SCOPE")
        if code != symbol:
            continue
        # 1-day and 3-day are distinct reports, never added together.
        horizon = row.get("range_days")
        if (row.get("ticker", symbol[:6]) != symbol[:6]
                or type(horizon) is not int or horizon not in (1, 3)
                or ("trade_date" in row and _date(row["trade_date"]) != day)):
            raise ContractError("INVALID_EVENT_SCOPE")
        numeric = {
            name: _decimal(row.get(name), nonnegative=name in {"buy_value", "sell_value"})
            for name in ("buy_value", "sell_value", "net_value", "change", "org_net_value")
        }
        _insert(items, horizon, {"range_days": horizon, **numeric})
    return {
        "kind": "dragon_tiger", "trade_date": day.isoformat(), "board_type": "all",
        "currency": "CNY", "amount_unit": "CNY", "items": [items[key] for key in sorted(items)],
    }


def _link(value, ident, local_day):
    if type(value) is not str or len(value) > 128:
        return None
    link, claimed = _LINK.fullmatch(value), _NUMERIC_NEWS_ID.fullmatch(ident)
    if not link or not claimed or link.group(2) != claimed.group(1):
        return None
    # Domain and concrete path are allowlisted. When a date is available,
    # insist it agrees rather than routing to a URL for an unrelated item.
    raw = link.group(1)
    try:
        day = _date(f"{raw[:4]}-{raw[4:6]}-{raw[6:]}")
    except ContractError:
        return None
    return value if local_day is not None and day == local_day else None


def _news(data, symbol, received):
    values, has_more = data.get("items"), data.get("has_more")
    if type(values) is not list or len(values) > NEWS_LIMIT or type(has_more) is not bool:
        raise ContractError("INVALID_EVENT_ENVELOPE")
    items = {}
    for row in values:
        if type(row) is not dict:
            raise ContractError("INVALID_EVENT_ROW")
        if any(k in row and row[k] != symbol for k in ("thscode", "instrument_id")):
            raise ContractError("INVALID_EVENT_SCOPE")
        ident = row.get("id")
        if type(ident) is not str or not _ID.fullmatch(ident):
            raise ContractError("INVALID_EVENT_ID")
        stamp = row.get("publish_time_ms")
        if stamp is not None and type(stamp) is not int:
            raise ContractError("INVALID_EVENT_DATE")
        instant = None if stamp is None else _ms(stamp)
        if instant is not None and instant > received:
            raise ContractError("INVALID_EVENT_DATE")
        local_day = None if instant is None else instant.astimezone(CST).date()
        _insert(items, ident, {
            "id": ident,
            "title": _text(row.get("title"), 512, required=True),
            "publisher": _text(row.get("source"), 128),
            "published_at": None if instant is None else _iso(instant),
            "published_on": None if local_day is None else local_day.isoformat(),
            "url": _link(row.get("jump_url"), ident, local_day),
        })
    return {
        "kind": "stock_news", "currency": None, "has_more": has_more,
        "items": sorted(items.values(), key=lambda x: (x["published_at"] or "", x["id"]), reverse=True),
    }


def normalize_event(action, symbol, data, received):
    """Normalize only allowlisted fields of a provider-success 'data' object."""
    _scope(action, symbol)
    if type(data) is not dict:
        raise ContractError("INVALID_EVENT_ENVELOPE")
    fetched = _instant(received, UTC)
    venue = "XSHG" if symbol.endswith(".SH") else "XSHE"
    result = (_board(data, symbol, venue, fetched) if action == "a_dragon_tiger"
              else _news(data, symbol, fetched))
    return {
        "source": "HiThink Financial-API", "synthetic": False, "market": "CN_A",
        "instrument_id": symbol, "venue": venue, "received_at": _iso(fetched),
        "provider_batch_at": None, "historical_as_of_verified": False, **result,
    }
