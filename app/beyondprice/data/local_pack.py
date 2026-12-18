
"""Strict local data pack normalization; no I/O or verification of user claims."""
import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

MAX_BYTES, MAX_ROWS = 1048576, 2000
TRUST = "USER_SUPPLIED_UNVERIFIED"
_ID = r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}"
_UTC = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
_NUM = r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,8})?"
_TOP = "schema_version market symbol venue currency rows".split()
_EQUITY = ("record_id supersedes period_end published_at available_at source_title document_id "
           "locator excerpt net_profit_cny operating_cash_flow_cny").split()
_CANDLE = "start_at end_at available_at closed open high low close volume_btc".split()


class PackError(ValueError):
    def __init__(self, code, row=None):
        self.code, self.row = code, row
        super().__init__(code if row is None else f"{code}: row {row}")


def fail(code):
    raise PackError(code)


def require_keys(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        fail("INVALID_FIELDS")


def unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            fail("DUPLICATE_KEY")
        obj[k] = v
    return obj


def read_int(value):
    if len(value) > 18:
        fail("INVALID_JSON_NUMBER")
    return int(value)


def match(value, pattern, code="INVALID_IDENTIFIER"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value, re.ASCII):
        fail(code)
    return value


def utc(value):
    match(value, _UTC, "INVALID_UTC_TIME")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        fail("INVALID_UTC_TIME")


def period(value):
    match(value, r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "INVALID_PERIOD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        fail("INVALID_PERIOD")


def safe_text(value, limit):
    if not isinstance(value, str):
        fail("INVALID_TEXT")
    value = unicodedata.normalize("NFC", value).strip(" ")
    if not value or len(value) > limit or any(unicodedata.category(c)[0] == "C" for c in value):
        fail("INVALID_TEXT")
    if re.search(r"(?:[a-z][a-z0-9+.-]*://|[<>\\])", value, re.I):
        fail("INVALID_TEXT")
    return value


def decimal(value, *, positive=False, nonnegative=False):
    number = Decimal(match(value, _NUM, "INVALID_DECIMAL"))
    if (positive and number <= 0) or (nonnegative and number < 0):
        fail("INVALID_DECIMAL")
    if not number:
        return "0"
    fixed = format(number, "f")
    return fixed.rstrip("0").rstrip(".") if "." in fixed else fixed


def disclosure(row):
    require_keys(row, _EQUITY)
    match(row["record_id"], _ID)
    if row["supersedes"] is not None:
        match(row["supersedes"], _ID)
    end = period(row["period_end"])
    published, available = utc(row["published_at"]), utc(row["available_at"])
    if published.date() < end or available < published:
        fail("INVALID_AVAILABILITY")
    return {**row, "source_title": safe_text(row["source_title"], 160),
            "document_id": match(row["document_id"], _ID), "locator": safe_text(row["locator"], 120),
            "excerpt": safe_text(row["excerpt"], 1200),
            "net_profit_cny": decimal(row["net_profit_cny"]),
            "operating_cash_flow_cny": decimal(row["operating_cash_flow_cny"])}


def candle(row):
    require_keys(row, _CANDLE)
    start, end, available = (utc(row[k]) for k in ("start_at", "end_at", "available_at"))
    if row["closed"] is not True or start.minute or start.second or end - start != timedelta(hours=1):
        fail("NOT_CLOSED_HOURLY")
    if available < end:
        fail("INVALID_AVAILABILITY")
    vals = {k: decimal(row[k], positive=True) for k in ("open", "high", "low", "close")}
    low, high = Decimal(vals["low"]), Decimal(vals["high"])
    if not all(low <= Decimal(vals[k]) <= high for k in ("open", "close")):
        fail("INVALID_PRICE_RANGE")
    return {**row, **vals, "volume_btc": decimal(row["volume_btc"], nonnegative=True)}


def canonical_bytes(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def distinct_rows(rows, converter, key):
    records = {}
    for i, row in enumerate(rows, 1):
        try:
            row = converter(row)
            ident = row[key]
            if ident in records and records[ident] != row:
                fail("CONFLICTING_DUPLICATE")
            records[ident] = row
        except PackError as exc:
            raise PackError(exc.code, i) from None
    return records


def disclosure_order(records):
    roots, next_ids = set(), set()
    for row in records.values():
        previous = row["supersedes"]
        if previous is None:
            if row["period_end"] in roots:
                fail("AMBIGUOUS_DISCLOSURE_CHAIN")
            roots.add(row["period_end"])
            continue
        parent = records.get(previous)
        if (not parent or previous in next_ids or parent["period_end"] != row["period_end"]
                or row["published_at"] < parent["published_at"]
                or row["available_at"] <= parent["available_at"]):
            fail("INVALID_DISCLOSURE_CHAIN")
        next_ids.add(previous)
    return sorted(records.values(), key=lambda row: (row["period_end"], row["available_at"], row["record_id"]))


def parse_pack(raw, *, authorized=False):
    """Return validated canonical pack with SHA-256; input annotations are untrusted."""
    if authorized is not True:
        fail("AUTHORIZATION_NOT_ACKNOWLEDGED")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        fail("INVALID_SIZE")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_int=read_int,
                         parse_float=lambda _: fail("INVALID_JSON_NUMBER"),
                         parse_constant=lambda _: fail("INVALID_JSON_NUMBER"))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        fail("INVALID_JSON")
    require_keys(obj, _TOP)
    if type(obj["schema_version"]) is not int or obj["schema_version"] != 1:
        fail("INVALID_VERSION")
    market = obj["market"]
    if market == "CN_A":
        symbol = match(obj["symbol"], r"[0-9]{6}\.(?:SH|SZ)")
        venue = "XSHG" if symbol.endswith(".SH") else "XSHE"
        if obj["venue"] != venue or obj["currency"] != "CNY":
            fail("INVALID_SCOPE")
    elif market == "BTC":
        match(obj["venue"], r"[A-Z][A-Z0-9-]{0,31}")
        if obj["symbol"] != "BTC-USDT" or obj["currency"] != "USDT":
            fail("INVALID_SCOPE")
    else:
        fail("INVALID_SCOPE")
    rows = obj["rows"]
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_ROWS:
        fail("INVALID_ROW_COUNT")
    if market == "CN_A":
        rows = disclosure_order(distinct_rows(rows, disclosure, "record_id"))
    else:
        rows = sorted(distinct_rows(rows, candle, "start_at").values(), key=lambda row: row["start_at"])
    pack = {**obj, "instrument_type": "equity" if market == "CN_A" else "spot", "trust": TRUST, "rows": rows}
    return {**pack, "pack_hash": hashlib.sha256(canonical_bytes(pack)).hexdigest()}


def evidence_as_of(pack, cutoff):
    """Deterministic subset; no ranking/LLM or fabricated gap-filling."""
    utc(cutoff)
    rows = [row for row in pack["rows"] if row["available_at"] <= cutoff]
    if pack["market"] == "CN_A":
        if not rows:
            return {"state": "INSUFFICIENT", "pack_hash": pack["pack_hash"], "as_of": cutoff, "rows": []}
        row = rows[-1]
        a, b = Decimal(row["operating_cash_flow_cny"]), Decimal(row["net_profit_cny"])
        return {"state": "ELIGIBLE", "pack_hash": pack["pack_hash"], "as_of": cutoff, "rows": [row],
                "cash_flow_comparison": "above" if a > b else "below" if a < b else "equal"}
    gaps = [[a["end_at"], b["start_at"]] for a,b in zip(rows, rows[1:]) if a["end_at"] != b["start_at"]]
    return {"state": "INSUFFICIENT" if len(rows)<2 else "GAPS" if gaps else "ELIGIBLE",
            "pack_hash": pack["pack_hash"], "as_of": cutoff, "rows": rows, "gaps": gaps}
