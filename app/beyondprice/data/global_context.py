"""Latest-only public U.S. macro observations. Not a point-in-time research feed."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from csv import DictReader
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from io import StringIO
import re
from threading import Lock
from time import monotonic

_FED_HOST = "www.federalreserve.gov"
_FED_PATH = "/releases/h10/current/"
_TREASURY_HOST = "home.treasury.gov"
_TREASURY_VIEW = "/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve"
_TREASURY_CSV = "/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all?type=daily_treasury_real_yield_curve&field_tdr_date_value={year}&page&_format=csv"
_LIMIT = 512 * 1024
_DECIMAL = re.compile(r"-?[0-9]{1,5}(?:\.[0-9]{1,8})?", re.ASCII)
_MONTH_NAMES = "january february march april may june july august september october november december".split()
_MONTHS = {form: i for i, name in enumerate(_MONTH_NAMES, 1) for form in (name, name[:3])}
_MONTHS["sept"] = 9
_META = OrderedDict((
    ("broad_usd", ("index_jan_2006_100", "Federal Reserve Board H.10", "https://" + _FED_HOST + _FED_PATH)),
    ("us_real_10y", ("percent", "U.S. Department of the Treasury", "https://" + _TREASURY_HOST + _TREASURY_VIEW)),
    ("usd_cny", ("cny_per_usd", "Federal Reserve Board H.10", "https://" + _FED_HOST + _FED_PATH)),
))


def _download(host, path):
    conn = HTTPSConnection(host, timeout=5)
    try:
        conn.request("GET", path, headers={"Accept": "text/csv,text/html;q=0.9", "Accept-Encoding": "identity",
                    "User-Agent": "BeyondPrice/1.0 (local public macro reader)"})
        r = conn.getresponse()
        if r.status != 200 or r.getheader("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("invalid response")
        data = r.read(_LIMIT + 1)
        if len(data) > _LIMIT:
            raise ValueError("oversized")
        return data.decode("utf-8-sig")
    finally:
        conn.close()


class _FedParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.publications = [], []
        self.table = self.row = self.cell = self.publication = None
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if tag == "table":
            if self.table is not None:
                self.depth += 1
            elif "statistics" in classes:
                self.table, self.depth = [], 1
        if self.depth == 1 and tag == "tr":
            self.row = []
        elif self.depth == 1 and self.row is not None and tag in ("th", "td"):
            self.cell = []
        elif tag == "div" and "dates" in classes:
            self.publication = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        if self.publication is not None:
            self.publication.append(data)

    def handle_endtag(self, tag):
        if self.depth == 1 and self.cell is not None and tag in ("th", "td"):
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif self.depth == 1 and self.row is not None and tag == "tr":
            self.table.append(self.row)
            self.row = None
            self.cell = None
        elif self.depth and tag == "table":
            self.depth -= 1
            if self.depth == 0:
                self.tables.append(self.table)
                self.table = self.row = self.cell = None
        if tag == "div" and self.publication is not None:
            self.publications.append(" ".join("".join(self.publication).split()))
            self.publication = None


def _decimal(v, *, signed=False):
    if v in ("", "ND", "N/A", "."):
        return None
    if not _DECIMAL.fullmatch(v) or (not signed and Decimal(v) <= 0):
        raise ValueError("invalid observation")
    return v


def _fed(text, today):
    parser = _FedParser()
    parser.feed(text)
    parser.close()
    headers = []
    for p in parser.publications:
        m = re.fullmatch(r"Release Date: ([A-Za-z]+) (\d{1,2}), (\d{4})", p)
        if m and m[1].lower() in _MONTHS:
            headers.append(date(int(m[3]), _MONTHS[m[1].lower()], int(m[2])))
    tables = [t for t in parser.tables if t and t[0][:2] == ["COUNTRY", "CURRENCY"]]
    if len(headers) != 1 or len(tables) != 1 or headers[0] > today:
        raise ValueError("unknown H.10 release")
    released, table = headers[0], tables[0]
    obs = []
    for value in table[0][2:]:
        m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2})", value)
        if not m or m[1].lower() not in _MONTHS:
            raise ValueError("unknown H.10 date")
        month = _MONTHS[m[1].lower()]
        d = date(released.year - (month > released.month), month, int(m[2]))
        if not timedelta(0) <= released - d <= timedelta(days=14) or obs and d <= obs[-1]:
            raise ValueError("invalid H.10 dates")
        obs.append(d)
    if not 3 <= len(obs) <= 7:
        raise ValueError("unexpected data width")
    result = {}
    for ident, name, unit in (("broad_usd", "1) BROAD", "JAN06=100"), ("usd_cny", "CHINA, P.R.", "YUAN")):
        hits = [row for row in table[1:] if row[:1] == [name]]
        if len(hits) != 1 or hits[0][1:2] != [unit] or len(hits[0]) != len(obs) + 2:
            result[ident] = None
            continue
        try:
            values = [(d, _decimal(v)) for d, v in zip(obs, hits[0][2:])]
            result[ident] = next(((d, v, released) for d, v in reversed(values) if v is not None), None)
        except ValueError:
            result[ident] = None
    return result


def _treasury(text, today):
    reader = DictReader(StringIO(text, newline=""))
    if reader.fieldnames != ["Date", "5 YR", "7 YR", "10 YR", "20 YR", "30 YR"]:
        raise ValueError("unknown real yield columns")
    values = {}
    for n, row in enumerate(reader, 1):
        if n > 370 or None in row or any(v is None for v in row.values()):
            raise ValueError("unexpected real yield row")
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", row["Date"])
        if not m:
            raise ValueError("invalid real yield date")
        d = date(int(m[3]), int(m[1]), int(m[2]))
        if d in values or d.year != today.year or d > today:
            raise ValueError("invalid real yield dates")
        values[d] = _decimal(row["10 YR"], signed=True)
    return next(((d, values[d], None) for d in sorted(values, reverse=True) if values[d] is not None), None)


class GlobalContext:
    def __init__(self, *, download=_download, utcnow=lambda: datetime.now(timezone.utc), mono=monotonic):
        self._download, self._utcnow, self._mono = download, utcnow, mono
        self._lock = Lock()
        self._cache = None

    def _source(self, kind, today):
        try:
            if kind == "fed":
                return _fed(self._download(_FED_HOST, _FED_PATH), today)
            return {"us_real_10y": _treasury(self._download(_TREASURY_HOST, _TREASURY_CSV.format(year=today.year)), today)}
        except (HTTPException, OSError, ValueError, UnicodeError):
            return {}

    def read(self):
        with self._lock:
            now = self._utcnow()
            if self._cache and self._mono() < self._cache[0] and self._cache[1] == now.date():
                return self._cache[2]
            with ThreadPoolExecutor(max_workers=2) as pool:
                fed = pool.submit(self._source, "fed", now.date())
                treasury = pool.submit(self._source, "treasury", now.date())
                reports = {**fed.result(), **treasury.result()}
            rows = []
            for ident, (unit, provider, url) in _META.items():
                report = reports.get(ident)
                status = ("unavailable" if ident not in reports else "missing" if report is None else
                          "stale" if (now.date() - report[0]).days > 14 else "available")
                rows.append({
                    "id": ident, "unit": unit, "source": provider, "source_url": url,
                    "status": status, "observation_date": report[0].isoformat() if report else None,
                    "release_date": report[2].isoformat() if report and report[2] else None,
                    "value": report[1] if report else None,
                })
            payload = {
                "scope": "local_latest_observations",
                "retrieved_at": self._utcnow().isoformat(timespec="seconds").replace("+00:00", "Z"),
                "series": rows,
            }
            ttl = 900 if all(r["status"] == "available" for r in rows) else 90
            self._cache = (self._mono() + ttl, now.date(), payload)
            return payload
