"""Curated public filing locators, not a full disclosure coverage or PDF store."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from types import MappingProxyType

_CST = timezone(timedelta(hours=8))
_KIND = "filing_version"
_SOURCE = "CNINFO"
_CASES = MappingProxyType({
    "301607.SZ": (
        ("1225175090", "2026-04-27", "首报", 7, None, None),
        ("1225283007", "2026-05-07", "更正版", None, "1225175090", "1225283004"),
    ),
})
_PERIOD = "2025-12-31"


def _pdf(identifier, published_on, page=None):
    suffix = f"#page={page}" if page else ""
    return f"https://static.cninfo.com.cn/finalpage/{published_on}/{identifier}.PDF{suffix}"


def filing_version(symbol, as_of, *, today=None):
    """Daily cutoff in Asia/Shanghai; never infer an intraday publish time."""
    if type(symbol) is not str or not re.fullmatch(r"[0-9]{6}[.](SH|SZ)", symbol):
        raise ValueError("symbol")
    if type(as_of) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", as_of):
        raise ValueError("cutoff")
    cutoff = date.fromisoformat(as_of)
    current = today or datetime.now(_CST).date()
    if not date(1990, 1, 1) <= cutoff < current:
        raise ValueError("cutoff")
    history = _CASES.get(symbol)
    selected = next((row for row in reversed(history or ()) if row[1] <= as_of), None)
    result = dict(kind=_KIND, source=_SOURCE, scope="curated_locator_only",
                  instrument_id=symbol, synthetic=False,
                  cutoff_date=as_of, cutoff_timezone="Asia/Shanghai",
                  cutoff_granularity="end_of_day", record=None)
    if not history:
        return {**result, "state": "not_covered"}
    if not selected:
        return {**result, "state": "not_yet_disclosed"}
    identifier, published_on, edition, page, supersedes, correction = selected
    record = dict(document_id=identifier, report_period_end=_PERIOD, published_on=published_on,
                  edition=edition, source_url=_pdf(identifier, published_on, page),
                  supersedes=supersedes, correction_url=_pdf(correction, published_on, 1) if correction else None)
    # Identifies this selection/locator, not the bytes of an unmirrored PDF.
    body = json.dumps(record, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {**result, "state": "available", "record": record, "locator_sha256": sha256(body).hexdigest()}
