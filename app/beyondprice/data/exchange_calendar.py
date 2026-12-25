"""Versioned scheduled A-share closures from venue annual public notices.

2025–2027 annual venue schedules are currently verified. This is a scheduled calendar,
not a real-time market status feed or a source of individual suspensions.
"""
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from types import MappingProxyType


_VENUES = frozenset(("XSHG", "XSHE"))
_DAY = timedelta(days=1)
_MAX_SPAN_DAYS = 3660
_MAX_ROWS = 3660

# The two exchanges published matching ranges for each covered year.
# Inclusive calendar dates; compensatory working weekends remain closed.
_RANGE_MMDD = MappingProxyType({
    2025: (("01-01", "01-01"), ("01-28", "02-04"), ("04-04", "04-06"),
           ("05-01", "05-05"), ("05-31", "06-02"), ("10-01", "10-08")),
    2026: (("01-01", "01-03"), ("02-15", "02-23"), ("04-04", "04-06"),
           ("05-01", "05-05"), ("06-19", "06-21"), ("09-25", "09-27"),
           ("10-01", "10-07")),
    2027: (("01-01", "01-03"), ("02-05", "02-13"), ("04-03", "04-05"),
           ("05-01", "05-05"), ("06-09", "06-09"), ("09-15", "09-15"),
           ("10-01", "10-07")),
})
_NOTICES = MappingProxyType({
    (2025, "XSHG"): ("2024-12-23", "https://www.sse.com.cn/disclosure/announcement/general/c/c_20241223_10767108.shtml"),
    (2025, "XSHE"): ("2024-12-23", "https://investor.szse.cn/disclosure/notice/general/t20241223_611283.html"),
    (2026, "XSHG"): ("2025-12-22", "https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml"),
    (2026, "XSHE"): ("2025-12-22", "https://www.szse.cn/disclosure/notice/general/t20251222_618087.html"),
    # 2027 issuer notices: SSE 4229, SZSE 492 (issuer text published on the
    # Securities Times capital-market disclosure platform, not a direct venue URL).
    (2027, "XSHG"): ("2026-12-23", "https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml"),
    (2027, "XSHE"): ("2026-12-23", "https://stcn.com/xinpi/jg-detail.html?id=10140063"),
})
_RANGES = {
    year: tuple((date.fromisoformat(f"{year}-{lo}"), date.fromisoformat(f"{year}-{hi}"))
                for lo, hi in ranges)
    for year, ranges in _RANGE_MMDD.items()
}


def _parse_date(day):
    if type(day) is not str or len(day) != 10:
        return None
    try:
        result = date.fromisoformat(day)
    except ValueError:
        return None
    return result if day == result.isoformat() else None


def _is_scheduled_closed(day):
    return day.weekday() >= 5 or any(lo <= day <= hi for lo, hi in _RANGES[day.year])


def market_day(venue, day):
    """Return scheduled_open, scheduled_closed or unknown, never live market status."""
    d = day if type(day) is date else _parse_date(day)
    if type(venue) is not str or venue not in _VENUES or d is None or (d.year, venue) not in _NOTICES:
        return "unknown"
    return "scheduled_closed" if _is_scheduled_closed(d) else "scheduled_open"


def coverage(venue, rows):
    """Audit daily bars strictly within their returned date bounds.

    A blank scheduled-open date is a candidate gap, not proof of data loss.
    We cannot decide whether the stock was suspended. Dates outside verified
    annual publications remain unclassified, including weekends.
    """
    result = dict(scope="scheduled_exchange_sessions_only",
                  venue=venue if type(venue) is str and venue in _VENUES else None,
                  first_date=None, last_date=None, coverage_complete=False,
                  known_closure_between=0, candidate_missing_dates=[], unexpected_dates=[],
                  source_urls=[], notices=[])
    if result["venue"] is None or not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        return result
    if not 0 < len(rows) <= _MAX_ROWS:
        return result
    days = set()
    for row in rows:
        parsed = _parse_date(row.get("trading_date")) if isinstance(row, Mapping) else None
        if parsed is None or parsed in days:
            return result
        days.add(parsed)

    first, last = min(days), max(days)
    result.update(first_date=first.isoformat(), last_date=last.isoformat())
    span = (last - first).days
    if span > _MAX_SPAN_DAYS:
        return result
    years = range(first.year, last.year + 1)
    notices = [
        dict(venue=venue, year=year, published_on=_NOTICES[(year, venue)][0],
             url=_NOTICES[(year, venue)][1])
        for year in years if (year, venue) in _NOTICES
    ]
    result.update(notices=notices, source_urls=[notice["url"] for notice in notices],
                  coverage_complete=len(days) > 1 and len(notices) == len(years))
    for offset in range(span + 1):
        day = first + _DAY * offset
        if (day.year, venue) not in _NOTICES:
            continue
        closed = _is_scheduled_closed(day)
        if day in days and closed:
            result["unexpected_dates"].append(day.isoformat())
        if first < day < last:
            if closed:
                result["known_closure_between"] += 1
            elif day not in days:
                result["candidate_missing_dates"].append(day.isoformat())
    return result
