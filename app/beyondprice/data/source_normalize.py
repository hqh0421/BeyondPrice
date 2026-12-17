"""Inert, offline parsers for synthetic provider-shaped fixtures only."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import urlsplit

UTC = timezone.utc
CST = timezone(timedelta(hours=8))
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)


class ContractError(ValueError):
    """Stable failure reason; never embeds raw payloads or request headers."""


def _instant(value, zone=UTC):
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ContractError("INVALID_TIME")
    try:
        if value.utcoffset() is not None:
            return value.astimezone(zone)
    except (OverflowError, ValueError):
        pass
    raise ContractError("INVALID_TIME")


def _ms(value):
    # Explicit 13-digit financial-era millisecond fixture contract, not unit inference.
    if type(value) not in (int, str) or not re.fullmatch(r"[1-9][0-9]{12}", str(value)):
        raise ContractError("INVALID_MILLISECONDS")
    return EPOCH + timedelta(milliseconds=int(value))


def _amount(value, *, positive=False):
    if type(value) not in (str, int, Decimal) or len(str(value)) > 64:
        raise ContractError("INVALID_NUMBER")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ContractError("INVALID_NUMBER") from exc
    if (not result.is_finite() or result < 0 or (positive and result == 0)
            or abs(result.adjusted()) > 30 or abs(result.as_tuple().exponent) > 30):
        raise ContractError("INVALID_NUMBER")
    return result


def _values(o, h, lo, c, volume, turnover):
    o, h, lo, c = (_amount(x, positive=True) for x in (o, h, lo, c))
    if not lo <= min(o, c) <= max(o, c) <= h:
        raise ContractError("INVALID_OHLC")
    return dict(open=o, high=h, low=lo, close=c, volume=_amount(volume),
                turnover=_amount(turnover))


def _store(rows, key, row):
    if key in rows and rows[key] != row:
        raise ContractError("CONFLICTING_DUPLICATE")
    rows[key] = row


def _check_fixture(fixture_only):
    if fixture_only is not True:
        raise ContractError("FIXTURE_ONLY")


def hithink_daily(payload, *, thscode, interval, adjust, start, end, as_of,
                  fixture_only=False):
    """Trading-date labels only: neither date_ms nor batch timestamp proves PIT."""
    _check_fixture(fixture_only)
    if not isinstance(thscode, str) or not re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", thscode):
        raise ContractError("INVALID_SCOPE")
    if (interval, adjust) != ("1d", "none"):
        raise ContractError("INVALID_SCOPE")
    if type(start) is not date or type(end) is not date or start >= end:
        raise ContractError("INVALID_WINDOW")
    market_today = _instant(as_of, CST).date()
    if (not isinstance(payload, dict) or type(payload.get("code")) is not int
            or payload["code"] != 0):
        raise ContractError("UPSTREAM_REJECTED")
    data = payload.get("data")
    items = data.get("item") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ContractError("INVALID_ENVELOPE")
    rows = {}
    for item in items:
        if not isinstance(item, dict):
            raise ContractError("INVALID_ROW")
        if "thscode" in item and item.get("thscode") != thscode:
            raise ContractError("INVALID_SCOPE")
        date_ms = item.get("date_ms")
        if type(date_ms) is not int:
            raise ContractError("INVALID_MILLISECONDS")
        day = _ms(date_ms).astimezone(CST).date()
        if not (start <= day < end) or day >= market_today:
            continue
        values = _values(*(item.get(k) for k in ("open_price", "high_price",
                         "low_price", "close_price", "volume", "turnover")))
        if values["volume"] != values["volume"].to_integral_value():
            raise ContractError("INVALID_SHARE_COUNT")
        _store(rows, day, dict(values, synthetic=True, source="hithink-fixture",
               instrument=thscode, trading_date=day, interval="1d", adjust="none",
               currency="CNY", quantity_unit="share", effective_available_at=None))
    return tuple(rows[k] for k in sorted(rows))


def okx_spot(payload, *, instrument, venue, product, bar, start, end, as_of,
             fixture_only=False):
    """Normalize closed 1H spot bars; confirmation observation is not publication."""
    _check_fixture(fixture_only)
    if (instrument, venue, product, bar) != ("BTC-USDT", "OKX", "SPOT", "1H"):
        raise ContractError("INVALID_SCOPE")
    start, end, as_of = map(_instant, (start, end, as_of))
    if start >= end or (start - EPOCH) % HOUR or (end - EPOCH) % HOUR:
        raise ContractError("INVALID_WINDOW")
    if not isinstance(payload, dict) or payload.get("code") != "0":
        raise ContractError("UPSTREAM_REJECTED")
    items = payload.get("data")
    if not isinstance(items, list):
        raise ContractError("INVALID_ENVELOPE")
    rows = {}
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) != 9:
            raise ContractError("INVALID_ROW")
        ts, o, h, lo, c, vol, vol_ccy, vol_quote, confirm = item
        if type(ts) is not str:
            raise ContractError("INVALID_MILLISECONDS")
        opened = _ms(ts)
        if (opened-EPOCH) % HOUR:
            raise ContractError("INVALID_ALIGNMENT")
        if confirm not in ("0", "1"):
            raise ContractError("INVALID_CONFIRMATION")
        closed = opened + HOUR
        if confirm != "1" or opened < start or closed > min(end, as_of):
            continue
        values = _values(o, h, lo, c, vol, vol_quote)
        alternate_quote_volume = _amount(vol_ccy)
        _store(rows, opened, dict(values, synthetic=True, source="okx-fixture",
               instrument=instrument, venue=venue, product=product, interval=bar,
               currency="USDT", quantity_unit="BTC", vol_ccy=alternate_quote_volume,
               confirmation="1", bar_start_at=opened, bar_end_at=closed,
               effective_available_at=None))
    return tuple(rows[k] for k in sorted(rows))


def disclosure_metadata(fixture, *, fixture_only=False):
    """Normalize a deliberately fake disclosure metadata record, never its body."""
    _check_fixture(fixture_only)
    if not isinstance(fixture, dict) or fixture.get("synthetic") is not True:
        raise ContractError("FIXTURE_ONLY")
    source = fixture.get("source")
    if source not in ("SSE-fixture", "CNINFO-fixture"):
        raise ContractError("INVALID_SCOPE")
    link = fixture.get("url")
    if (not isinstance(link, str) or any(x in link for x in ("?", "#", "\\"))
            or any(x.isspace() or ord(x) < 32 or ord(x) == 127 for x in link)):
        raise ContractError("INVALID_FIXTURE_URL")
    try:
        url = urlsplit(link)
    except ValueError as exc:
        raise ContractError("INVALID_FIXTURE_URL") from exc
    expected = "sse.invalid" if source == "SSE-fixture" else "cninfo.invalid"
    if (url.scheme != "https" or url.netloc != expected
            or not url.path.startswith("/") or url.query or url.fragment):
        raise ContractError("INVALID_FIXTURE_URL")
    ids = {}
    for key in ("disclosure_id", "issuer_id", "version_id", "supersedes_id"):
        value = fixture.get(key)
        if value is None and key == "supersedes_id":
            ids[key] = None
        elif isinstance(value, str) and re.fullmatch(r"DEMO-[A-Z0-9-]{1,60}", value):
            ids[key] = value
        else:
            raise ContractError("INVALID_IDENTIFIER")
    if ids["supersedes_id"] == ids["version_id"]:
        raise ContractError("INVALID_VERSION")
    day = fixture.get("published_date")
    if type(day) is not date:
        raise ContractError("INVALID_DATE")
    stamp = fixture.get("published_at")
    if stamp is not None:
        stamp = _instant(stamp)
        if _instant(stamp, CST).date() != day:
            raise ContractError("INCONSISTENT_DATE")
    return dict(ids, synthetic=True, source=source, url=link, published_date=day,
                published_at=stamp, time_precision="timestamp" if stamp else "date",
                effective_available_at=None)
