"""Bounded, latest-first official evidence reads for one-company research.

The caller decides when these public providers are enabled. This module keeps
only process-local cache entries and accepts no caller-controlled upstream URL.
"""
from __future__ import annotations

from collections import OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPSConnection
import json
import re
from threading import Event, Lock
from time import monotonic
from urllib.parse import urlsplit
from xml.etree import ElementTree


_SEC = "SEC EDGAR"
_SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
_SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK"
_SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK"
_SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
_SEC_URLS = re.compile(r"https://data\.sec\.gov/(?:api/xbrl/companyfacts|submissions)/CIK[0-9]{10}\.json")
_BLS = "U.S. Bureau of Labor Statistics"
_BLS_API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
_CPI_SERIES = "CUUR0000SA0"
_JOBS_SERIES = "LNS14000000"
_TREASURY = "U.S. Department of the Treasury"
_TREASURY_API = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
                 "?data=daily_treasury_yield_curve&field_tdr_date_value=")
_FED = "Federal Reserve Board H.10"
_FED_URL = "https://www.federalreserve.gov/releases/h10/current/"
_WB = "World Bank World Development Indicators"
_WB_URL = ("https://api.worldbank.org/v2/country/CHN;USA/indicator/NY.GDP.MKTP.KD.ZG;FP.CPI.TOTL.ZG"
           "?source=2&format=json&mrnev=1&per_page=20")
_NBS = "中国国家统计局"
_NBS_URL = "https://www.stats.gov.cn/sj/zxfb/rss.xml"
_NBS_RELEASE_URL = re.compile(r"https://www\.stats\.gov\.cn/sj/zxfb/[0-9]{6}/t[0-9]{8}_[0-9]{5,12}\.html")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_SYMBOL = re.compile(r"[A-Z][A-Z0-9]{0,7}(?:[.-][A-Z0-9]{1,4})?")
_CONTACT = re.compile(r".+\s+[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A"}
_FILING_TITLES = {
    "10-K": "年度报告", "10-K/A": "年度报告修订", "10-Q": "季度报告", "10-Q/A": "季度报告修订",
    "8-K": "重大事项披露", "8-K/A": "重大事项披露修订",
    "20-F": "境外发行人年度报告", "20-F/A": "境外发行人年度报告修订",
    "6-K": "境外发行人披露", "6-K/A": "境外发行人披露修订",
}

# Each fallback has a documented US GAAP scope. Discrete debt components
# and average/diluted shares cannot stand in for period-end balances.
_FIELDS = {
    "revenue": ("营业收入", "USD", True, (
        "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    )),
    "op_profit": ("营业利润", "USD", True, ("OperatingIncomeLoss",)),
    "net_income": ("归属于母公司的净利润", "USD", True, ("NetIncomeLoss",)),
    "ocf": ("经营活动净现金流", "USD", True, ("NetCashProvidedByUsedInOperatingActivities",)),
    "capex": ("购买固定资产的现金支出", "USD", True, ("PaymentsToAcquirePropertyPlantAndEquipment",)),
    "equity": ("归属于母公司的权益", "USD", False, ("StockholdersEquity",)),
    "debt": ("短期及长期债务与融资租赁负债", "USD", False, (
        "DebtAndFinanceLeaseObligations", "DebtAndCapitalLeaseObligations",
    )),
    "cash": ("现金及现金等价物", "USD", False, ("CashAndCashEquivalentsAtCarryingValue",)),
    "shares": ("期末普通股股数", "shares", False, ("CommonStockSharesOutstanding",)),
}

_KIB = 1024
_MIB = _KIB * _KIB
_CACHE_BYTES = 20 * _MIB
_CACHE_ITEMS = 24
_SOURCE_RULES = {
    "sec_tickers": (_SEC, 2 * _MIB, 6 * 3600),
    "sec_facts": (_SEC, 8 * _MIB, 3600),
    "sec_submissions": (_SEC, 4 * _MIB, 3600),
    "bls": (_BLS, 64 * _KIB, 6 * 3600),
    "treasury": (_TREASURY, 1024 * _KIB, 1800),
    "fed": (_FED, 512 * _KIB, 3600),
    "world_bank": (_WB, 64 * _KIB, 6 * 3600),
    "nbs": (_NBS, 8 * _MIB, 6 * 3600),
}
_USER_AGENT = "BeyondPrice/1.0 (local public research evidence reader)"


@dataclass(frozen=True)
class _Response:
    body: bytes
    retrieved_at: str


class _Unavailable(Exception):
    """A static, safe message suitable for displaying in research evidence."""

    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after


def _utcnow():
    return datetime.now(timezone.utc)


def _iso_timestamp(instant):
    return instant.isoformat(timespec="seconds").replace("+00:00", "Z")


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _decimal(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    if isinstance(value, str) and len(value) > 64:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or not -18 <= number.as_tuple().exponent <= 18 or number.adjusted() > 19:
        return None
    return number


def _number_text(value):
    return format(value if value else abs(value), "f")


def _json(body):
    return json.loads(body, parse_float=Decimal)


def _xml(body):
    if b"\0" in body or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", body, re.IGNORECASE):
        raise ValueError("unsafe XML")
    return ElementTree.fromstring(body)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _array(value):
    return value if isinstance(value, list) else []


def _clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _symbol(value):
    if not isinstance(value, str) or not value.isascii():
        raise ValueError("请输入有效的美国证券代码。")
    code = value.strip().upper()
    if not _SYMBOL.fullmatch(code):
        raise ValueError("请输入有效的美国证券代码。")
    return code


def _cik(value):
    digits = str(value)
    if not re.fullmatch(r"[0-9]{1,10}", digits) or int(digits) == 0:
        return None
    return int(digits)


def _sec_identity(value):
    if not isinstance(value, str) or not value.isascii() or not 5 <= len(value) <= 240:
        return None
    if any(not 32 <= ord(char) <= 126 for char in value):
        return None
    value = value.strip()
    return value if _CONTACT.fullmatch(value) else None


def _ticker_cik(body, symbol):
    values = _mapping(body).values()
    ticker = symbol.replace(".", "-")
    matches = {
        _cik(row.get("cik_str")) for row in values
        if isinstance(row, dict) and row.get("ticker") == ticker
    }
    matches.discard(None)
    return matches.pop() if len(matches) == 1 else None


def _accession_directory(cik, accession):
    return f"{_SEC_ARCHIVES}/{cik}/{accession.replace('-', '')}"


def _filing_records(submissions, cik, cutoff):
    if _cik(submissions.get("cik")) != cik:
        raise ValueError("unexpected SEC submissions issuer")
    recent = _mapping(_mapping(submissions.get("filings")).get("recent"))
    fields = ("accessionNumber", "filingDate", "reportDate", "form", "primaryDocument")
    columns = [_array(recent.get(key)) for key in fields]
    if not columns[0] or len({len(column) for column in columns}) != 1:
        return []
    result = {}
    for accession, filed, period, form, document in zip(*columns):
        filed_date = _date(filed)
        if (not isinstance(form, str) or form not in _FILING_TITLES
                or not isinstance(accession, str) or not _ACCESSION.fullmatch(accession)
                or not filed_date or filed_date > cutoff):
            continue
        report_date = _date(period)
        if report_date and report_date > filed_date:
            report_date = None
        root = _accession_directory(cik, accession)
        if not isinstance(document, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", document):
            document = f"{accession}-index.html"
        result.setdefault(accession, {
            "title": f"{form} · {_FILING_TITLES[form]}", "url": f"{root}/{document}",
            "as_of": filed, "form": form, "report_date": report_date.isoformat() if report_date else None,
            "accession": accession, "source": _SEC,
        })
    return sorted(result.values(), key=lambda item: (item["as_of"], item["accession"]), reverse=True)


def _recent_filings(records):
    counts = defaultdict(int)
    result = []
    for record in records:
        category = record["form"].split("/")[0]
        category = {"20-F": "10-K", "6-K": "8-K"}.get(category, category)
        if counts[category] < 4:
            result.append(record)
            counts[category] += 1
    return result


@dataclass(frozen=True)
class _Fact:
    start: date | None
    end: date
    filed: date
    accession: str
    form: str
    fiscal_year: int | None


def _fact_period(row, duration, cutoff):
    if not isinstance(row, dict) or row.get("fp") != "FY":
        return None
    form, accession = row.get("form"), row.get("accn")
    if not isinstance(form, str) or form not in _ANNUAL_FORMS:
        return None
    if not isinstance(accession, str) or not _ACCESSION.fullmatch(accession):
        return None
    if any(key in row for key in ("dimensions", "segment")):
        return None
    start, end, filed = (_date(row.get(key)) for key in ("start", "end", "filed"))
    if not end or not filed or not end <= filed <= cutoff:
        return None
    if duration:
        if not start or not 350 <= (end - start).days + 1 <= 380:
            return None
    elif row.get("start") is not None:
        return None
    fiscal_year = row.get("fy")
    if type(fiscal_year) is not int or not 1900 <= fiscal_year <= cutoff.year + 1:
        fiscal_year = None
    return _Fact(start, end, filed, accession, form, fiscal_year)


def _field_facts(taxonomy, field, cutoff):
    _, unit, duration, tags = _FIELDS[field]
    facts = defaultdict(dict)
    for tag in tags:
        concept = _mapping(taxonomy.get(tag))
        for row in _array(_mapping(concept.get("units")).get(unit)):
            period = _fact_period(row, duration, cutoff)
            if period is None:
                continue
            value = _decimal(row.get("val"))
            if value is None:
                continue
            if field in {"capex", "debt", "cash", "shares"} and value < 0:
                continue
            if field == "shares" and value != value.to_integral_value():
                continue
            facts[period].setdefault(tag, set()).add(value)
    return facts


def _annual_intervals(field_facts, filings):
    """Use report-period metadata, or infer the reporting year for a local import.

    Without submissions the closest full-year flow in the accession establishes
    the original period. FY in Companyfacts identifies the filing year, and its
    comparative observations therefore carry the same FY as the current period.
    """
    dates = {item["accession"]: _date(item["report_date"]) for item in filings}
    flows = defaultdict(set)
    for field, facts in field_facts.items():
        if _FIELDS[field][2]:
            for period in facts:
                flows[period.accession].add(period)

    by_year = defaultdict(list)
    for accession, periods in flows.items():
        report_end = dates.get(accession)
        if report_end is None:
            report_end = max(period.end for period in periods)
            periods = {
                p for p in periods if p.end == report_end and (p.filed - p.end).days <= 180
            }
        else:
            periods = {p for p in periods if p.end == report_end}
        # An unambiguous start, fiscal year and disclosure is required.
        if len(periods) != 1:
            continue
        period = periods.pop()
        year = period.fiscal_year
        if year is None or abs(year - period.end.year) > 1:
            continue
        by_year[year].append(period)
    return by_year


def _financial_evidence(history, field_facts, cutoff, cik, filings):
    intervals = _annual_intervals(field_facts, filings)
    by_accession = {item["accession"]: item for item in filings}
    evidence = []
    incomplete_amendment = False
    dollar_tags = set()
    for year in sorted(intervals, reverse=True)[:5]:
        choices = intervals[year]
        if len({(p.start, p.end) for p in choices}) != 1:
            continue
        period = max(choices, key=lambda p: (p.filed, p.form.endswith("/A"), p.accession))
        # A recent amendment may have changed the account even when no new
        # Companyfacts are available. Avoid presenting the old row in that case.
        if any(item["form"].endswith("/A") and item["form"] in _ANNUAL_FORMS
               and item["report_date"] == period.end.isoformat() and item["as_of"] >= period.filed.isoformat()
               and item["accession"] != period.accession for item in filings):
            other_amendments = [
                item for item in filings if item["form"] in {"10-K/A", "20-F/A"}
                and item["report_date"] == period.end.isoformat()
                and (item["as_of"], item["accession"]) > (period.filed.isoformat(), period.accession)
            ]
            if other_amendments:
                incomplete_amendment = True
                continue

        row = {
            "year": year, "period_start": period.start.isoformat(), "period_end": period.end.isoformat(),
            "filed": period.filed.isoformat(), "accession": period.accession,
        }
        filing = by_accession.get(period.accession)
        url = (filing["url"] if filing else
               f"{_accession_directory(cik, period.accession)}/{period.accession}-index.html")
        for field, (label, unit, duration, allowed_tags) in _FIELDS.items():
            key = _Fact(period.start if duration else None, period.end, period.filed, period.accession,
                        period.form, period.fiscal_year)
            values = field_facts[field].get(key, {})
            for tag in allowed_tags:
                candidates = values.get(tag, ())
                if len(candidates) > 1:
                    break  # ambiguous preferred concept; do not substitute another concept
                if len(candidates) == 1:
                    value = _number_text(next(iter(candidates)))
                    row[field] = value
                    evidence.append({
                        "label": f"FY {year} {label}", "source": _SEC, "as_of": row["filed"],
                        "value": value, "url": url, "kind": "filed_fact", "field": field,
                        "unit": unit, "period_start": row["period_start"] if duration else None,
                        "period_end": row["period_end"], "filing_date": row["filed"],
                        "accession": period.accession, "concept": f"us-gaap:{tag}",
                    })
                    if unit == "USD":
                        dollar_tags.add(tag)
                    break
        if len(row) > 5:
            history.append(row)
    history.reverse()
    return evidence, incomplete_amendment, dollar_tags


_QUARTER_FORMS = {"10-Q", "10-Q/A"}
_QUARTER_FIELDS = (
    "revenue", "op_profit", "net_income", "ocf", "capex", "cash", "debt", "equity", "shares",
)
_PERIOD_NAMES = {
    "standalone_quarter": "单季度",
    "fiscal_ytd": "财年累计",
    "period_end_snapshot": "季度末",
}


def _quarterly_evidence(taxonomy, filings):
    """Read matching 10-Q facts in their reported basis. Never infer discrete cash flows."""
    selected = {}
    for filing in filings:  # Latest filed version first, same order as the SEC index.
        end = filing["report_date"]
        if filing["form"] in _QUARTER_FORMS and end:
            selected.setdefault(end, filing)
    selected = {item["accession"]: item for _, item in sorted(selected.items(), reverse=True)[:3]}
    if not selected:
        return []

    candidates = defaultdict(dict)
    for field in _QUARTER_FIELDS:
        _, unit, duration, tags = _FIELDS[field]
        for tag in tags:
            concept = _mapping(taxonomy.get(tag))
            for row in _array(_mapping(concept.get("units")).get(unit)):
                if not isinstance(row, dict) or type(row.get("accn")) is not str:
                    continue
                accession = row["accn"]
                filing = selected.get(accession)
                if (not filing or row.get("form") != filing["form"] or row.get("end") != filing["report_date"]
                        or row.get("filed") != filing["as_of"] or any(key in row for key in ("dimensions", "segment"))):
                    continue
                period, year = row.get("fp"), row.get("fy")
                end, start = _date(row.get("end")), _date(row.get("start"))
                if period not in ("Q1", "Q2", "Q3") or type(year) is not int or not end or abs(year-end.year) > 1:
                    continue
                if duration:
                    if not start or start > end:
                        continue
                    days = (end-start).days + 1
                    if 75 <= days <= 105:
                        basis = "standalone_quarter"
                    elif (period == "Q2" and 165 <= days <= 200) or (period == "Q3" and 250 <= days <= 300):
                        basis = "fiscal_ytd"
                    else:
                        continue
                else:
                    if row.get("start") is not None:
                        continue
                    basis = "period_end_snapshot"
                value = _decimal(row.get("val"))
                if value is None or (field in ("capex", "debt", "cash", "shares") and value < 0):
                    continue
                if field == "shares" and value != value.to_integral_value():
                    continue
                key = accession, field, basis
                candidates[key].setdefault(tag, set()).add((start, value, year, period))

    evidence = []
    for accession, filing in selected.items():
        for field in _QUARTER_FIELDS:
            label, unit, _, tags = _FIELDS[field]
            for basis, basis_label in _PERIOD_NAMES.items():
                possible = candidates.get((accession, field, basis), {})
                for tag in tags:
                    if tag not in possible:
                        continue
                    if len(possible[tag]) == 1:
                        start, value, year, period = next(iter(possible[tag]))
                        evidence.append({
                            "label": f"FY{year} {period} {basis_label}{label}", "source": _SEC,
                            "as_of": filing["as_of"], "value": _number_text(value), "url": filing["url"],
                            "kind": "sec_quarterly_fact", "field": field, "unit": unit, "period_basis": basis,
                            "fiscal_year": year, "fiscal_period": period,
                            "period_start": start.isoformat() if start else None, "period_end": filing["report_date"],
                            "filing_date": filing["as_of"], "accession": accession, "concept": f"us-gaap:{tag}",
                        })
                    break  # An ambiguous preferred tag cannot fall back to a different definition.
    return evidence


def _company_result(symbol):
    return {
        "symbol": symbol, "currency": "USD", "cik": None, "name": None, "history": [],
        "evidence": [], "quarterly_evidence": [], "filings": [], "warnings": [],
    }


def parse_sec_companyfacts(symbol, payload, *, as_of=None, submissions=None, expected_cik=None):
    """Normalize an explicitly supplied Companyfacts JSON object or JSON bytes.

    Imported payloads are attributed to SEC but cannot establish ticker ownership
    by themselves. With submissions, the data adapter also checks the CIK.
    An inclusive cutoff works at the granularity of SEC's disclosed filing date.
    """
    symbol = _symbol(symbol)
    cutoff = date.today() if as_of is None else (_date(as_of) if isinstance(as_of, str) else as_of)
    if type(cutoff) is not date or cutoff > date.today():
        raise ValueError("请输入有效的研报截止日期。")
    if isinstance(payload, (bytes, str)):
        if len(payload) > _SOURCE_RULES["sec_facts"][1]:
            raise ValueError("SEC Companyfacts 文件超过读取限制。")
        payload = _json(payload)
    if not isinstance(payload, dict) or _cik(payload.get("cik")) is None:
        raise ValueError("SEC Companyfacts 缺少有效的发行人 CIK。")
    cik = _cik(payload["cik"])
    if expected_cik is not None and cik != expected_cik:
        raise ValueError("SEC Companyfacts 的发行人与所选证券不匹配。")
    if submissions is not None and not isinstance(submissions, dict):
        raise ValueError("SEC submissions 格式无效。")
    filings = [] if submissions is None else _filing_records(submissions, cik, cutoff)
    if submissions is not None:
        tickers = _array(submissions.get("tickers"))
        if tickers and symbol.replace(".", "-") not in tickers:
            raise ValueError("SEC submissions 未确认所选证券代码。")

    result = _company_result(symbol)
    result.update(cik=cik, name=_clean_text(payload.get("entityName"), 160) or None,
                  filings=_recent_filings(filings), cutoff=cutoff.isoformat())
    taxonomy = _mapping(_mapping(payload.get("facts")).get("us-gaap"))
    fields = {field: _field_facts(taxonomy, field, cutoff) for field in _FIELDS}
    evidence, amendment_gap, dollar_tags = _financial_evidence(result["history"], fields, cutoff, cik, filings)
    for row in evidence:
        row["origin"] = "sec_live" if expected_cik is not None else "user_import_unverified"
    result["evidence"] = evidence
    result["quarterly_evidence"] = _quarterly_evidence(taxonomy, filings)
    for row in result["quarterly_evidence"]:
        row["origin"] = "sec_live" if expected_cik is not None else "user_import_unverified"
    if not dollar_tags:
        result["warnings"].append("SEC Companyfacts 暂无可核对的 USD US GAAP 完整年度期间。")
    if amendment_gap:
        result["warnings"].append("部分年度已有 SEC 修订公告但缺少同版结构化年度数据，相关年度暂列缺失。")
    if result["history"]:
        result["warnings"].append("年度各字段来自同一份年度披露。比较期重述、自定义标签、分部和单季度未纳入。")
    if expected_cik is None:
        result["warnings"].append("本地导入依赖所选证券与 CIK 的人工核对，来源仅是所提供文件。")
    return result


def _observation(label, source, period, value, url, response, *, unit, release_date=None):
    return {
        "label": label, "source": source, "as_of": period, "value": _number_text(value), "url": url,
        "kind": "observation", "unit": unit, "release_date": release_date, "retrieved_at": response.retrieved_at,
    }


def _bls(response, series, today):
    data = _mapping(_json(response.body))
    if data.get("status") != "REQUEST_SUCCEEDED":
        _, backoff = _source_failure(data)
        raise _Unavailable(f"{_BLS} 当前未返回所需时间序列。", backoff)
    hits = [points for points in _array(_mapping(data.get("Results")).get("series"))
            if isinstance(points, dict) and points.get("seriesID") == series]
    if len(hits) != 1:
        return []
    values = defaultdict(set)
    for row in _array(hits[0].get("data")):
        if not isinstance(row, dict) or not isinstance(row.get("period"), str):
            continue
        if not re.fullmatch(r"M(?:0[1-9]|1[0-2])", row["period"]):
            continue
        month = _date(f"{row.get('year')}-{row['period'][1:]}-01")
        value = _decimal(row.get("value"))
        if month is not None and (month.year, month.month) < (today.year, today.month) and value is not None:
            if (series == _CPI_SERIES and value > 0) or (series == _JOBS_SERIES and 0 <= value <= 100):
                values[month].add(value)
    values = {period: candidates.pop() for period, candidates in values.items() if len(candidates) == 1}
    if not values:
        return []
    month = max(values)
    url = f"https://data.bls.gov/timeseries/{series}"
    if series == _JOBS_SERIES:
        return [_observation("美国失业率（季调）", _BLS, month.isoformat()[:7], values[month], url, response, unit="%")]
    result = [_observation("美国 CPI-U 指数（全项，未经季调）", _BLS, month.isoformat()[:7],
                           values[month], url, response, unit="1982–84=100")]
    prior = values.get(month.replace(year=month.year - 1))
    if prior:
        rate = ((values[month] / prior - 1) * 100).quantize(Decimal("0.1"))
        row = _observation("美国 CPI-U 同比（全项，未经季调）", _BLS, month.isoformat()[:7],
                           rate, url, response, unit="%")
        row["method"] = "同一 BLS 指数的同月同比，四舍五入至 0.1 个百分点"
        result.append(row)
    return result


def _source_failure(data):
    messages = _array(data.get("message"))
    for message in messages:
        if isinstance(message, str) and any(term in message.lower() for term in ("threshold", "limit", "quota")):
            return True, 12 * 3600
    return False, 0


def _treasury(response, today, year):
    root = _xml(response.body)
    atom = "{http://www.w3.org/2005/Atom}"
    metadata = "{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}"
    field = "{http://schemas.microsoft.com/ado/2007/08/dataservices}"
    if root.tag != atom + "feed":
        return []
    values = defaultdict(set)
    for entry in root.findall(f"{atom}entry/{atom}content/{metadata}properties"):
        raw_date = entry.findtext(field + "NEW_DATE") or ""
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T00:00:00", raw_date):
            continue
        observed = _date(raw_date[:10])
        rate = _decimal(entry.findtext(field + "BC_10YEAR"))
        if observed and observed.year == year and observed <= today and rate is not None and -100 < rate < 100:
            values[observed].add(rate)
    values = {observed: candidates.pop() for observed, candidates in values.items() if len(candidates) == 1}
    if not values:
        return []
    observed = max(values)
    url = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"
    return [_observation("美国 10 年期国债名义平价收益率", _TREASURY, observed.isoformat(),
                         values[observed], url, response, unit="%")]


def _fed(response, today):
    # Reuse the validated H.10 release parser also used on the market page.
    from .global_context import _fed as parse_h10
    series = parse_h10(response.body.decode("utf-8-sig"), today)
    result = []
    for key, label, unit in (
        ("broad_usd", "美联储广义美元指数", "2006-01=100"),
        ("usd_cny", "美元兑人民币（美联储参考价）", "CNY/USD"),
    ):
        if series.get(key) is None:
            continue
        period, value, released = series[key]
        value = _decimal(value)
        if value is not None:
            result.append(_observation(label, _FED, period.isoformat(), value, _FED_URL, response,
                                       unit=unit, release_date=released.isoformat()))
    return result


def _world_bank(response, today):
    raw = _array(_json(response.body))
    if len(raw) != 2:
        return []
    metadata, values = _mapping(raw[0]), _array(raw[1])
    updated = _date(metadata.get("lastupdated"))
    if updated and updated > today:
        return []
    countries = {"CHN": "中国", "USA": "美国"}
    indicators = {"NY.GDP.MKTP.KD.ZG": "实际 GDP 年增长率", "FP.CPI.TOTL.ZG": "CPI 年通胀率"}
    observations = defaultdict(set)
    for item in values:
        if not isinstance(item, dict):
            continue
        country, indicator = item.get("countryiso3code"), _mapping(item.get("indicator")).get("id")
        year = item.get("date")
        value = _decimal(item.get("value"))
        if (isinstance(country, str) and country in countries
                and isinstance(indicator, str) and indicator in indicators
                and isinstance(year, str) and re.fullmatch(r"[0-9]{4}", year)
                and 1900 <= int(year) < today.year and value is not None):
            observations[country, indicator, year].add(value)
    observations = {key: candidates.pop() for key, candidates in observations.items() if len(candidates) == 1}
    rows = []
    for country, country_label in countries.items():
        for indicator, label in indicators.items():
            candidates = [key for key in observations if key[:2] == (country, indicator)]
            if not candidates:
                continue
            key = max(candidates)
            url = f"https://data.worldbank.org/indicator/{indicator}?locations={'CN' if country == 'CHN' else 'US'}"
            row = _observation(f"{country_label} {label}（年度）", _WB, key[2], observations[key], url, response, unit="%")
            if updated and updated <= today:
                row["dataset_updated_at"] = updated.isoformat()
            row["source_terms"] = "https://data.worldbank.org/summary-terms-of-use"
            row["attribution"] = "World Bank, World Development Indicators; see linked indicator metadata for original sources and terms."
            rows.append(row)
    return rows


_NBS_TOPICS = (
    ("居民消费价格", re.compile(r"^[0-9]{4}年[0-9]{1,2}月份(?:全国)?居民消费价格")),
    ("工业生产者价格", re.compile(r"^[0-9]{4}年[0-9]{1,2}月份(?:全国)?工业生产者")),
    ("采购经理指数", re.compile(r"^[0-9]{4}年[0-9]{1,2}月(?:份)?中国采购经理指数")),
    ("国民经济运行", re.compile(r"^(?:[0-9]{4}年)?(?:[0-9]{1,2}月份|前[一二三]季度|上半年|全年)国民经济")),
)
_NBS_MONTH = re.compile(r"^([0-9]{4})年([0-9]{1,2})月")


def _nbs(response, today):
    root = _xml(response.body)
    if root.tag != "rss":
        return []
    candidates = {}
    for item in root.findall("channel/item")[:100]:
        title = _clean_text(item.findtext("title"), 180)
        url = _clean_text(item.findtext("link"), 200)
        posted = _clean_text(item.findtext("pubDate"), 40)
        if not _NBS_RELEASE_URL.fullmatch(url) or not re.fullmatch(r"[0-9-]{10} [0-9:]{8}", posted):
            continue
        released = _date(posted[:10])
        if released is None or released > today:
            continue
        for topic, pattern in _NBS_TOPICS:
            if not pattern.match(title) or (topic in candidates and candidates[topic]["as_of"] >= released.isoformat()):
                continue
            row = {
                "label": f"中国{topic}发布索引", "source": _NBS, "as_of": released.isoformat(),
                "value": title, "url": url, "kind": "release_index", "release_date": released.isoformat(),
                "retrieved_at": response.retrieved_at,
                "source_terms": "https://www.stats.gov.cn/wzgl/202302/t20230217_1912857.html",
            }
            month = _NBS_MONTH.match(title)
            if month:
                if not (1 <= int(month[2]) <= 12 and (int(month[1]), int(month[2])) <= (released.year, released.month)):
                    continue
                row["observation_period"] = f"{month[1]}-{int(month[2]):02}"
            candidates[topic] = row
            break
    return list(candidates.values())


def _allowed_request(kind, url):
    if kind == "sec_tickers":
        return url == _SEC_TICKERS
    if kind == "sec_facts":
        return url.startswith(_SEC_FACTS) and bool(_SEC_URLS.fullmatch(url))
    if kind == "sec_submissions":
        return url.startswith(_SEC_SUBMISSIONS) and bool(_SEC_URLS.fullmatch(url))
    if kind == "bls":
        return url in {_BLS_API + _CPI_SERIES, _BLS_API + _JOBS_SERIES}
    if kind == "treasury":
        return bool(re.fullmatch(re.escape(_TREASURY_API) + r"[0-9]{4}", url))
    return url == {"fed": _FED_URL, "world_bank": _WB_URL, "nbs": _NBS_URL}.get(kind)


def _retry_seconds(header):
    if not header:
        return 0
    try:
        delay = int(header)
    except ValueError:
        try:
            delay = (parsedate_to_datetime(header) - _utcnow()).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return 0
    return max(0, min(86400, delay))


def _download(url, agent, maximum, timeout, deadline):
    """Use standard public HTTPS verification with no redirect handling."""
    parts = urlsplit(url)
    path = f"{parts.path}?{parts.query}" if parts.query else parts.path
    connection = HTTPSConnection(parts.hostname, timeout=timeout)
    try:
        connection.request("GET", path, headers={
            "User-Agent": agent, "Accept": "application/json, application/xml, text/html;q=0.9",
            "Accept-Encoding": "identity", "Connection": "close",
        })
        with connection.getresponse() as response:
            if response.status != 200:
                retry = _retry_seconds(response.getheader("Retry-After")) if response.status in {429, 503} else 0
                if response.status in {403, 429, 503}:
                    retry = max(retry, 300)
                raise _Unavailable("上游未返回可用数据。", retry)
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise _Unavailable("上游响应编码不受支持。")
            length = response.getheader("Content-Length", "")
            if length and (not re.fullmatch(r"[0-9]{1,12}", length) or int(length) > maximum):
                raise _Unavailable("上游响应超过读取限制。")
            chunks = bytearray()
            while len(chunks) <= maximum:
                if monotonic() >= deadline:
                    raise _Unavailable("上游读取超时。")
                block = response.read1(min(64 * _KIB, maximum - len(chunks) + 1))
                if not block:
                    break
                chunks.extend(block)
            if len(chunks) > maximum:
                raise _Unavailable("上游响应超过读取限制。")
            if length and len(chunks) != int(length):
                raise _Unavailable("上游响应不完整。")
            return bytes(chunks)
    finally:
        connection.close()


class _Traffic:
    """Process-wide upstream pacing and backoff, shared across report clients."""

    def __init__(self):
        self._lock = Lock()
        self._sec_next = 0.0
        self._bls_requests = []
        self._backoff = {}

    def attempt(self, source, deadline):
        while True:
            with self._lock:
                now = monotonic()
                if now >= deadline:
                    raise _Unavailable("公开资料读取超时。")
                if now < self._backoff.get(source, 0):
                    raise _Unavailable("公开来源暂在退避期。")
                if source == _BLS:
                    self._bls_requests = [stamp for stamp in self._bls_requests if now - stamp < 86400]
                    if len(self._bls_requests) >= 20:
                        raise _Unavailable("BLS 已达到本进程每日免注册读取额度。")
                    self._bls_requests.append(now)
                if source != _SEC or now >= self._sec_next:
                    if source == _SEC:
                        self._sec_next = now + 0.25
                    return
                delay = self._sec_next - now
            if now + delay >= deadline:
                raise _Unavailable("SEC 读取额度排队超时。")
            Event().wait(delay)

    def pause(self, source, seconds):
        if seconds:
            with self._lock:
                self._backoff[source] = max(self._backoff.get(source, 0), monotonic() + seconds)


_TRAFFIC = _Traffic()


class ResearchSources:
    """Read official evidence on demand. No scheduler, disk persistence or keys."""

    def __init__(self, user_agent=None, timeout=5, total_timeout=14, *, download=_download, utcnow=_utcnow):
        self._sec_agent = _sec_identity(user_agent)
        self._timeout = max(0.1, min(10.0, float(timeout)))
        self._total_timeout = max(self._timeout, min(20.0, float(total_timeout)))
        self._download, self._utcnow = download, utcnow
        self._lock = Lock()
        self._cache = OrderedDict()
        self._cache_size = 0
        self._pending = {}

    @property
    def sec_enabled(self):
        return bool(self._sec_agent)

    def _cache_response(self, url, response, ttl):
        previous = self._cache.pop(url, None)
        if previous:
            self._cache_size -= previous[1]
        size = len(response.body) if isinstance(response, _Response) else 0
        self._cache[url] = monotonic() + ttl, size, response
        self._cache_size += size
        while len(self._cache) > _CACHE_ITEMS or self._cache_size > _CACHE_BYTES:
            _, (_, removed, _) = self._cache.popitem(last=False)
            self._cache_size -= removed

    def _get(self, kind, url, deadline):
        if not _allowed_request(kind, url):
            raise _Unavailable("公开来源地址不在允许列表。")
        source, maximum, ttl = _SOURCE_RULES[kind]
        if source == _SEC and not self._sec_agent:
            raise _Unavailable("SEC 实时来源需要配置已授权的声明身份。")
        while True:
            with self._lock:
                now = monotonic()
                if now >= deadline:
                    raise _Unavailable("公开资料读取超时。")
                previous = self._cache.get(url)
                if previous and now < previous[0]:
                    self._cache.move_to_end(url)
                    if isinstance(previous[2], str):
                        raise _Unavailable(previous[2])
                    return previous[2]
                pending = self._pending.get(url)
                if pending is None:
                    pending = self._pending[url] = Event()
                    break
            pending.wait(deadline - now)

        try:
            _TRAFFIC.attempt(source, deadline)
            request_deadline = min(deadline, monotonic() + self._timeout)
            remaining = request_deadline - monotonic()
            if remaining <= 0:
                raise _Unavailable("公开资料读取超时。")
            body = self._download(url, self._sec_agent if source == _SEC else _USER_AGENT,
                                  maximum, remaining, request_deadline)
            if not isinstance(body, bytes) or len(body) > maximum:
                raise _Unavailable("上游响应超过读取限制。")
            if monotonic() >= request_deadline:
                raise _Unavailable("上游读取超时。")
            response = _Response(body, _iso_timestamp(self._utcnow()))
            with self._lock:
                self._cache_response(url, response, ttl)
            return response
        except (OSError, HTTPException, ValueError, _Unavailable) as exc:
            if isinstance(exc, _Unavailable):
                message, retry = str(exc), exc.retry_after
            else:
                message, retry = "上游连接或读取失败。", 0
            _TRAFFIC.pause(source, retry)
            with self._lock:
                self._cache_response(url, message, max(90, retry))
            raise _Unavailable(message) from None
        finally:
            with self._lock:
                self._pending.pop(url).set()

    def us_company(self, symbol, *, companyfacts=None, as_of=None):
        """Return latest annual USD US GAAP facts and recent SEC filing links."""
        symbol = _symbol(symbol)
        today = self._utcnow().date()
        cutoff = today if as_of is None else (_date(as_of) if isinstance(as_of, str) else as_of)
        if type(cutoff) is not date or cutoff > today:
            raise ValueError("请输入有效的研报截止日期。")
        if companyfacts is not None:
            return parse_sec_companyfacts(symbol, companyfacts, as_of=cutoff)

        result = _company_result(symbol)
        result["cutoff"] = cutoff.isoformat()
        if cutoff < today:
            result["warnings"].append("\u5f53\u524d SEC \u8bc1\u5238\u4ee3\u7801\u4e0e CIK \u6620\u5c04\u4e0d\u4ee3\u8868\u5386\u53f2\u65f6\u70b9\uff1b\u8bf7\u5bfc\u5165\u5df2\u6838\u5bf9\u7684\u5386\u53f2 Companyfacts \u6587\u4ef6\u3002")
            return result
        if not self._sec_agent:
            result["warnings"].append("SEC 在线读取需要真实有效的声明身份，也可导入 SEC Companyfacts JSON。")
            return result

        deadline = monotonic() + self._total_timeout
        try:
            response = self._get("sec_tickers", _SEC_TICKERS, deadline)
            cik = _ticker_cik(_json(response.body), symbol)
        except (ValueError, RecursionError, _Unavailable) as exc:
            summary = str(exc) if isinstance(exc, _Unavailable) else "返回格式无法核对。"
            result["warnings"].append(f"SEC 代码映射未取得：{summary}")
            return result
        if cik is None:
            result["warnings"].append("SEC 公开证券代码表未能唯一确认该发行人。")
            return result

        result["cik"] = cik
        submissions = None
        try:
            response = self._get("sec_submissions", f"{_SEC_SUBMISSIONS}{cik:010}.json", deadline)
            submissions = _mapping(_json(response.body))
            result["filings"] = _recent_filings(_filing_records(submissions, cik, cutoff))
            result["name"] = _clean_text(submissions.get("name"), 160) or None
        except (ValueError, RecursionError, _Unavailable) as exc:
            submissions = None
            summary = str(exc) if isinstance(exc, _Unavailable) else "返回格式无法核对。"
            result["warnings"].append(f"SEC 披露索引未取得：{summary}")
        try:
            response = self._get("sec_facts", f"{_SEC_FACTS}{cik:010}.json", deadline)
            normalized = parse_sec_companyfacts(symbol, response.body, as_of=cutoff,
                                                submissions=submissions, expected_cik=cik)
        except (ValueError, RecursionError, _Unavailable) as exc:
            summary = str(exc) if isinstance(exc, _Unavailable) else "返回格式或发行人无法核对。"
            result["warnings"].append(f"SEC Companyfacts 未取得：{summary}")
        else:
            for row in normalized["evidence"] + normalized["quarterly_evidence"]:
                row["retrieved_at"] = response.retrieved_at
            normalized["warnings"] = result["warnings"] + normalized["warnings"]
            normalized["name"] = normalized["name"] or result["name"]
            result = normalized
        return result

    def _macro_source(self, kind, url, parser, deadline):
        source = _SOURCE_RULES[kind][0]
        try:
            response = self._get(kind, url, deadline)
            rows = parser(response)
            if rows:
                return rows, None
            return [], f"{source} 暂无可核对的观测或发布记录。"
        except _Unavailable as exc:
            _TRAFFIC.pause(source, exc.retry_after)
            return [], f"{source}：{exc}"
        except (ValueError, ElementTree.ParseError, RecursionError):
            return [], f"{source} 返回格式无法核对。"

    def macro(self):
        """Read current official observations. Publication vintages are unavailable."""
        today = self._utcnow().date()
        deadline = monotonic() + self._total_timeout
        requests = (
            ("bls", _BLS_API + _CPI_SERIES, lambda response: _bls(response, _CPI_SERIES, today)),
            ("bls", _BLS_API + _JOBS_SERIES, lambda response: _bls(response, _JOBS_SERIES, today)),
            ("treasury", _TREASURY_API + str(today.year), lambda response: _treasury(response, today, today.year)),
            ("fed", _FED_URL, lambda response: _fed(response, today)),
            ("world_bank", _WB_URL, lambda response: _world_bank(response, today)),
            ("nbs", _NBS_URL, lambda response: _nbs(response, today)),
        )
        # The fixed batch permits healthy providers to finish even when another
        # host stalls, while each response also respects its own request limit.
        pool = ThreadPoolExecutor(max_workers=len(requests))
        jobs = []
        try:
            jobs = [(kind, pool.submit(self._macro_source, kind, url, parser, deadline))
                    for kind, url, parser in requests]
            wait([future for _, future in jobs], timeout=max(0, deadline - monotonic()))
            evidence, warnings = [], []
            for kind, job in jobs:
                if job.done():
                    rows, warning = job.result()
                    evidence.extend(rows)
                    if warning and warning not in warnings:
                        warnings.append(warning)
                else:
                    source = _SOURCE_RULES[kind][0]
                    warning = f"{source} 公开资料读取超时。"
                    if warning not in warnings:
                        warnings.append(warning)
        finally:
            for _, job in jobs:
                job.cancel()
            pool.shutdown(wait=False)
        return {"scope": "latest_available_observations", "evidence": evidence, "warnings": warnings,
                "point_in_time": False, "source_terms": {
                    _SEC: "https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
                    _BLS: "https://www.bls.gov/opub/copyright-information.htm",
                    _WB: "https://data.worldbank.org/summary-terms-of-use",
                    _NBS: "https://www.stats.gov.cn/wzgl/202302/t20230217_1912857.html",
                }}
