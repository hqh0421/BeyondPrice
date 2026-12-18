"""Public read-only OKX BTC linear perpetual context, never a spot quote.

The caller must gate this provider to an explicitly enabled local personal context.
Data-use rights are independent of the source-code license.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.client import HTTPException, HTTPSConnection
import json
import re
from threading import Lock
from time import monotonic

from .okx_public import HOST, OKXPublicError

INSTRUMENT = "BTC-USDT-SWAP"
OI = "/api/v5/public/open-interest?instType=SWAP&instId=BTC-USDT-SWAP"
FUNDING = "/api/v5/public/funding-rate?instId=BTC-USDT-SWAP"
CAP = 32768
UTC = timezone.utc
NUM = re.compile(r"-?[0-9]{1,24}(?:\.[0-9]{1,30})?")
MS = re.compile(r"[1-9][0-9]{12}")
LIMIT = "LIVE_PROVIDER_LIMITED"
BAD = "LIVE_PROVIDER_INVALID"


def _iso(at):
    return at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _utc(at):
    if not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None:
        raise OKXPublicError(BAD)
    return at.astimezone(UTC)


def _time(value, optional=False):
    if optional and (value is None or value == ""):
        return None
    if not isinstance(value, str) or not MS.fullmatch(value):
        raise OKXPublicError(BAD)
    return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=int(value))


def _number(v, signed=False):
    if v is None or v == "":
        return None
    if type(v) is not str or not NUM.fullmatch(v):
        raise OKXPublicError(BAD)
    if signed and abs(Decimal(v)) > 1 or not signed and Decimal(v) < 0:
        raise OKXPublicError(BAD)
    return v


def _request(path):
    if path not in (OI, FUNDING):
        raise OKXPublicError(BAD)
    # No redirects, proxy discovery, private API, account or simulation headers.
    conn = HTTPSConnection(HOST, timeout=4)
    try:
        conn.request("GET", path, headers={"Accept": "application/json", "Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status == 429:
            raise OKXPublicError(LIMIT)
        if response.status in (408, 504) or response.status >= 500:
            raise OKXPublicError("LIVE_PROVIDER_UNAVAILABLE")
        if response.status != 200:
            raise OKXPublicError("LIVE_PROVIDER_REJECTED")
        if response.headers.get_content_type() != "application/json" or response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise OKXPublicError(BAD)
        return response.read(CAP + 1)
    except (OSError, HTTPException):
        raise OKXPublicError("LIVE_PROVIDER_UNAVAILABLE") from None
    finally:
        conn.close()


def _row(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= CAP:
        raise OKXPublicError(BAD)
    try:
        body = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        raise OKXPublicError(BAD) from None
    if type(body) is not dict:
        raise OKXPublicError(BAD)
    if body.get("code") in ("50011", "50040"):
        raise OKXPublicError(LIMIT)
    if body.get("code") != "0":
        raise OKXPublicError("LIVE_PROVIDER_REJECTED")
    data = body.get("data")
    if type(data) is not list or len(data) != 1 or type(data[0]) is not dict:
        raise OKXPublicError(BAD)
    row = data[0]
    if row.get("instType") != "SWAP" or row.get("instId") != INSTRUMENT:
        raise OKXPublicError(BAD)
    return row


def _parse(path, raw, now):
    row = _row(raw)
    stamp = _time(row.get("ts"))
    if stamp > now + timedelta(seconds=15):
        raise OKXPublicError(BAD)
    obj = {"source_at": _iso(stamp), "effective_available_at": None,
           "retrieved_at": _iso(now), "status": "ok"}
    if path == OI:
        vals = dict(contracts=_number(row.get("oi")), btc=_number(row.get("oiCcy")), usd=_number(row.get("oiUsd")))
        if all(v is None for v in vals.values()):
            raise OKXPublicError(BAD)
        if any(v is None for v in vals.values()):
            obj["status"] = "partial"
        obj.update(vals)
    else:
        forecast = _number(row.get("fundingRate"), signed=True)
        period = _time(row.get("fundingTime"))
        nxt = _time(row.get("nextFundingTime"), optional=True)
        if nxt is not None and nxt <= period:
            raise OKXPublicError(BAD)
        state = row.get("settState") or None
        if state not in (None, "processing", "settled"):
            raise OKXPublicError(BAD)
        settled = _number(row.get("settFundingRate"), signed=True) if state == "settled" else None
        if forecast is None and settled is None:
            raise OKXPublicError(BAD)
        obj.update(forecast_rate=forecast if period > now else None, settlement_at=_iso(period),
                   next_settlement_at=_iso(nxt) if nxt else None, settlement_state=state,
                   last_settled_rate=settled)
        if obj["forecast_rate"] is None or nxt is None:
            obj["status"] = "partial"
    if now - stamp >= timedelta(minutes=5):
        obj["status"] = "stale"
    return obj


def _summary(items):
    states = [items[name]["status"] for name in ("open_interest", "funding")]
    if all(s == "ok" for s in states):
        return "ok"
    return "unavailable" if all(s == "unavailable" for s in states) else "partial"


def _view(record, now):
    # A cached observation may cross settlement or freshness cutoffs during its
    # throttle window. Never renew capture/receive time on a cache hit.
    record = deepcopy(record)
    for name in ("open_interest", "funding"):
        part = record[name]
        if part["status"] == "unavailable":
            continue
        src = datetime.fromisoformat(part["source_at"].replace("Z", "+00:00"))
        if name == "funding" and part["forecast_rate"] is not None:
            settlement = datetime.fromisoformat(part["settlement_at"].replace("Z", "+00:00"))
            if settlement <= now:
                part.update(forecast_rate=None, status="partial")
        if now - src >= timedelta(minutes=5):
            part["status"] = "stale"
    record["status"] = _summary(record)
    return record


class OkxDerivativesClient:
    """Only two fixed unsigned public GETs; collapse concurrent refreshes."""
    def __init__(self, *, fetch=_request, utc_now=lambda: datetime.now(UTC), clock=monotonic):
        self._fetch, self._now, self._clock = fetch, utc_now, clock
        self._lock = Lock()
        self._record, self._next = None, 0

    def snapshot(self):
        with self._lock:
            if self._record is not None and self._clock() < self._next:
                return _view(self._record, _utc(self._now()))
            items, limited = {}, False
            for name, path in (("open_interest", OI), ("funding", FUNDING)):
                try:
                    if limited:
                        raise OKXPublicError(LIMIT)
                    raw = self._fetch(path)
                    items[name] = _parse(path, raw, _utc(self._now()))
                except OKXPublicError as exc:
                    permitted = (LIMIT, BAD, "LIVE_PROVIDER_REJECTED", "LIVE_PROVIDER_UNAVAILABLE")
                    code = exc.code if exc.code in permitted else BAD
                    items[name] = {"status": "unavailable", "error": code}
                    limited = code == LIMIT
                except (OSError, HTTPException):
                    items[name] = {"status": "unavailable", "error": "LIVE_PROVIDER_UNAVAILABLE"}

            status = _summary(items)
            self._record = {"source": "OKX_PUBLIC", "venue": "OKX", "product": "SWAP",
                            "instrument": INSTRUMENT, "synthetic": False, "status": status,
                            "retrieved_at": _iso(_utc(self._now())), **items}
            self._next = self._clock() + (60 if limited else 20)
            return _view(self._record, _utc(self._now()))
