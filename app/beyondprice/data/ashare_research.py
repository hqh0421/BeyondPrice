"""Standalone, zero-dependency A-share public research adapters (stdlib only).

Designed so BeyondPrice runs locally as a self-contained research app with no
external sidecar, MCP process, or mandatory vendor key. When licensed HiThink
credentials are configured, HiThink remains primary and these adapters act as
explicitly labeled fallbacks.

Strict scope & hygiene:
- Fixed HTTPS host allowlist, no proxy env vars, no redirects, 5s timeout.
- Bounded response sizes (256 KB max), Decimal string formatting, no raw logs.
- Every payload declares its true source, unit, date basis, and caveat.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import http.client
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode

from .ashare_public import (
    SOURCE_EASTMONEY,
    SOURCE_TENCENT,
    _dec,
    _iso,
    _json_loads,
    _mul,
    _parse_quote_lines,
    _parse_tencent_time,
    _parse_unix_time,
    _prefix_symbol,
    _secid,
    _share_int,
    _validate_stock,
)
from .source_normalize import CST, UTC
from .ttl_cache import TTLCache, ttl_for

_ALLOWED_HOSTS = frozenset((
    "qt.gtimg.cn",
    "web.ifzq.gtimg.cn",
    "push2.eastmoney.com",
    "push2his.eastmoney.com",
    "datacenter-web.eastmoney.com",
    "np-anotice-stock.eastmoney.com",
))
_TIMEOUT = 5.0
_MAX_BYTES = 256 * 1024
_COOLDOWN_SEC = 30.0
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BeyondPrice/1.0"
_DATE_RE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})")
_NOTICE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,48}")

STANDALONE_ACTIONS = frozenset((
    "a_valuation",
    "a_minute",
    "a_money_flow",
    "a_dividend",
    "a_events",
    "a_sectors",
))


class PublicResearchError(RuntimeError):
    """Sanitized error code; never embeds URLs or upstream payloads."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _default_transport(host: str, path: str, headers: dict[str, str]) -> bytes:
    if host not in _ALLOWED_HOSTS or not path.startswith("/"):
        raise PublicResearchError("PUBLIC_ASHARE_INVALID_SCOPE")
    conn = http.client.HTTPSConnection(host, timeout=_TIMEOUT)
    expires = monotonic() + _TIMEOUT
    try:
        conn.request("GET", path, headers={"User-Agent": _UA, "Accept": "*/*", **headers})
        resp = conn.getresponse()
        if resp.status == 429:
            raise PublicResearchError("PUBLIC_ASHARE_RATE_LIMIT")
        if resp.status != 200:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        size = resp.getheader("Content-Length")
        if size is not None and (not re.fullmatch(r"[0-9]{1,9}", size) or int(size) > _MAX_BYTES):
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE")
        chunks, left = [], _MAX_BYTES + 1
        while left and (remaining := expires - monotonic()) > 0:
            if conn.sock is not None:
                conn.sock.settimeout(remaining)
            block = resp.read1(min(left, 16384))
            if not block:
                break
            chunks.append(block)
            left -= len(block)
        if monotonic() > expires:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        if not left:
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE")
        return b"".join(chunks)
    except PublicResearchError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE") from None
    finally:
        conn.close()


def _day(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    m = _DATE_RE.match(raw.strip())
    return m.group(1) if m else None


def _signed_dec(raw) -> str | None:
    return _dec(raw, signed=True)


def _pos_dec(raw) -> str | None:
    return _dec(raw, positive=True)


def _clean_text(raw, limit: int = 200) -> str | None:
    if not isinstance(raw, str):
        return None
    text = " ".join(raw.split())
    if not text:
        return None
    safe = "".join(ch for ch in text if ch.isprintable() and ch not in "<>")
    return safe[:limit].strip() or None


def _em_datacenter_rows(body) -> list[dict]:
    if not isinstance(body, dict) or body.get("success") is not True:
        return []
    result = body.get("result")
    data = result.get("data") if isinstance(result, dict) else None
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _base_meta(source: str, symbol: str | None, kind: str, now: datetime) -> dict:
    meta = {
        "synthetic": False,
        "source": source,
        "market": "CN_A",
        "kind": kind,
        "received_at": _iso(now),
        "effective_available_at": None,
    }
    if symbol is not None:
        meta["instrument_id"] = symbol
        meta["venue"] = "XSHG" if symbol.endswith(".SH") else "XSHE"
    return meta


def _parse_json_safe(raw: bytes):
    try:
        return _json_loads(raw)
    except Exception:
        raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE") from None


def _validate_stock_safe(symbol: str) -> str:
    try:
        return _validate_stock(symbol)
    except Exception:
        raise PublicResearchError("PUBLIC_ASHARE_INVALID_SCOPE") from None


def _filter_quarter_rows(rows: list[dict], period: str) -> list[dict]:
    if period == "annual":
        return [r for r in rows if (_day(r.get("REPORT_DATE")) or "").endswith("-12-31")]
    return [r for r in rows if not (_day(r.get("REPORT_DATE")) or "").endswith("-12-31")]


class ASharePublicResearch:
    """Zero-dependency public research data provider for BeyondPrice."""

    def __init__(self, *, transport=_default_transport,
                 clock=lambda: datetime.now(UTC), mono=monotonic, cache=None):
        self._transport = transport
        self._clock = clock
        self._mono = mono
        self._cache = cache if cache is not None else (TTLCache() if transport is _default_transport else None)
        self._cooldown_until: dict[str, float] = {}
        self._lock = Lock()

    def _is_cooling(self, key: str) -> bool:
        with self._lock:
            return self._mono() < self._cooldown_until.get(key, 0.0)

    def _mark(self, key: str, ok: bool, code: str = "") -> None:
        with self._lock:
            if ok:
                self._cooldown_until.pop(key, None)
            else:
                wait = _COOLDOWN_SEC * 2 if code == "PUBLIC_ASHARE_RATE_LIMIT" else _COOLDOWN_SEC
                self._cooldown_until[key] = self._mono() + wait

    # ---- 1. Valuation & trading snapshot (Tencent -> Eastmoney) ----

    def valuation(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        order = (
            (SOURCE_TENCENT, lambda: self._tencent_valuation(symbol)),
            (SOURCE_EASTMONEY, lambda: self._eastmoney_valuation(symbol)),
        )
        active = [(s, fn) for s, fn in order if not self._is_cooling(f"val:{s}")] or list(order)
        last_err = "PUBLIC_ASHARE_UNAVAILABLE"
        for src, fn in active:
            try:
                res = fn()
                self._mark(f"val:{src}", True)
                return res
            except PublicResearchError as exc:
                self._mark(f"val:{src}", False, exc.code)
                last_err = exc.code
        raise PublicResearchError(last_err)

    def _tencent_valuation(self, symbol: str) -> dict:
        pref = _prefix_symbol(symbol)
        raw = self._transport("qt.gtimg.cn", f"/q={pref}", {"Referer": "https://gu.qq.com/"})
        now = self._clock()
        payload = _parse_quote_lines(raw).get(pref, "")
        parts = payload.split("~")
        if len(parts) < 47 or parts[2].strip() != symbol[:6]:
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE")
        price = _pos_dec(parts[3])
        if not price:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_TENCENT, symbol, "valuation", now),
            "currency": "CNY",
            "name": _clean_text(parts[1], 32),
            "symbol_time": _parse_tencent_time(parts[30], now),
            "last_price": price,
            "prev_close": _pos_dec(parts[4]),
            "change_pct": _signed_dec(parts[32]),
            "turnover_amount_cny": _mul(_dec(parts[37]), 10000),  # 万元 -> 元
            "turnover_rate_pct": _dec(parts[38]),
            "pe_dynamic": _signed_dec(parts[39]),
            # Do not label unverified optional offsets as earnings multiples.
            "pe_ttm": None,
            "pe_static": None,
            "pb": _signed_dec(parts[46]),
            "amplitude_pct": _dec(parts[43]),
            "float_market_cap_yi": _dec(parts[44]),
            "total_market_cap_yi": _dec(parts[45]),
            "volume_ratio": _dec(parts[49]) if len(parts) > 49 else None,
        }

    def _eastmoney_valuation(self, symbol: str) -> dict:
        query = urlencode({
            "secid": _secid(symbol), "fltt": "2",
            "fields": "f43,f48,f57,f58,f60,f86,f116,f117,f162,f167,f168,f170,f171",
        })
        raw = self._transport("push2.eastmoney.com", f"/api/qt/stock/get?{query}",
                              {"Referer": "https://quote.eastmoney.com/"})
        now = self._clock()
        body = _parse_json_safe(raw)
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or str(data.get("f57") or "") != symbol[:6]:
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE")
        price = _pos_dec(data.get("f43"))
        if not price:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")

        def _yi(raw_cny) -> str | None:
            v = _dec(raw_cny)
            if v is None:
                return None
            try:
                return format((Decimal(v) / Decimal("100000000")).quantize(Decimal("0.01")), "f")
            except (InvalidOperation, ArithmeticError):
                return None

        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, "valuation", now),
            "currency": "CNY",
            "name": _clean_text(data.get("f58"), 32),
            "symbol_time": _parse_unix_time(data.get("f86"), now),
            "last_price": price,
            "prev_close": _pos_dec(data.get("f60")),
            "change_pct": _signed_dec(data.get("f170")),
            "turnover_amount_cny": _dec(data.get("f48")),
            "turnover_rate_pct": _dec(data.get("f168")),
            "pe_dynamic": _signed_dec(data.get("f162")),
            "pe_ttm": None,
            "pe_static": None,
            "pb": _signed_dec(data.get("f167")),
            "amplitude_pct": _dec(data.get("f171")),
            "float_market_cap_yi": _yi(data.get("f117")),
            "total_market_cap_yi": _yi(data.get("f116")),
            "volume_ratio": None,
        }

    # ---- 2. Latest trading day 1-minute intraday timeline (Tencent) ----

    def minute(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        pref = _prefix_symbol(symbol)
        raw = self._transport(
            "web.ifzq.gtimg.cn",
            f"/appstock/app/minute/query?{urlencode({'code': pref})}",
            {"Referer": "https://gu.qq.com/"},
        )
        now = self._clock()
        body = _parse_json_safe(raw)
        node = ((body.get("data") or {}).get(pref) or {}) if isinstance(body, dict) else {}
        data_obj = node.get("data") if isinstance(node, dict) else None
        raw_date = str(data_obj.get("date") or "") if isinstance(data_obj, dict) else ""
        lines = data_obj.get("data") if isinstance(data_obj, dict) else None
        if not isinstance(lines, list) or not lines:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        trade_date = (f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                      if len(raw_date) == 8 and raw_date.isdigit() else None)
        points = []
        for entry in lines:
            if not isinstance(entry, str):
                continue
            cols = entry.split()
            if len(cols) < 2 or len(cols[0]) != 4 or not cols[0].isdigit():
                continue
            p = _pos_dec(cols[1])
            if not p:
                continue
            points.append({
                "time": f"{cols[0][:2]}:{cols[0][2:]}",
                "price": p,
                "cum_volume_shares": _share_int(_dec(cols[2]), 100) if len(cols) > 2 else None,
                "cum_turnover_cny": _dec(cols[3]) if len(cols) > 3 else None,
            })
        if not points:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        prices = [Decimal(pt["price"]) for pt in points]
        # Downsample evenly for compact agent consumption while preserving open/close.
        step = max(1, len(points) // 12)
        sampled = points[::step]
        if sampled[-1] is not points[-1]:
            sampled.append(points[-1])
        return {
            **_base_meta(SOURCE_TENCENT, symbol, "minute", now),
            "currency": "CNY",
            "trade_date": trade_date,
            "point_count": len(points),
            "open_price": points[0]["price"],
            "last_price": points[-1]["price"],
            "high_price": format(max(prices), "f"),
            "low_price": format(min(prices), "f"),
            "total_volume_shares": points[-1]["cum_volume_shares"],
            "total_turnover_cny": points[-1]["cum_turnover_cny"],
            "items": sampled[:16],
        }

    # ---- 3. Individual stock money flow (Eastmoney, provider estimate) ----

    def money_flow(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        query = urlencode({
            "secid": _secid(symbol), "lmt": "5", "klt": "101",
            "fields1": "f1,f2,f3",
            "fields2": "f51,f52,f53,f54,f55,f56",
        })
        raw = self._transport(
            "push2his.eastmoney.com",
            f"/api/qt/stock/fflow/daykline/get?{query}",
            {"Referer": "https://quote.eastmoney.com/"},
        )
        now = self._clock()
        body = _parse_json_safe(raw)
        data = body.get("data") if isinstance(body, dict) else None
        klines = data.get("klines") if isinstance(data, dict) else None
        if not isinstance(data, dict) or str(data.get("code") or "") != symbol[:6]:
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE")
        if not isinstance(klines, list) or not klines:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        items = []
        for line in klines[-5:]:
            if not isinstance(line, str):
                continue
            cols = line.split(",")
            d = _day(cols[0]) if cols else None
            if len(cols) < 6 or not d:
                continue
            items.append({
                "trade_date": d,
                "main_net_cny": _signed_dec(cols[1]),
                "small_net_cny": _signed_dec(cols[2]),
                "medium_net_cny": _signed_dec(cols[3]),
                "large_net_cny": _signed_dec(cols[4]),
                "super_large_net_cny": _signed_dec(cols[5]),
            })
        if not items:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, "money_flow", now),
            "currency": "CNY",
            "basis_note": "东财大/超大单估算分类，不代表实际机构持仓",
            "items": items,
        }

    # ---- 4. Dividend history (Eastmoney datacenter) ----

    def dividend(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        digits = symbol[:6]
        query = urlencode({
            "reportName": "RPT_SHAREBONUS_DET",
            "columns": "SECURITY_CODE,REPORT_DATE,EX_DIVIDEND_DATE,IMPL_PLAN_PROFILE,PRETAX_BONUS_RMB,ASSIGN_PROGRESS",
            "filter": f'(SECURITY_CODE="{digits}")',
            "pageNumber": "1", "pageSize": "6",
            "sortTypes": "-1", "sortColumns": "REPORT_DATE",
        })
        raw = self._transport("datacenter-web.eastmoney.com", f"/api/data/v1/get?{query}",
                              {"Referer": "https://data.eastmoney.com/"})
        now = self._clock()
        rows = _em_datacenter_rows(_parse_json_safe(raw))
        items = []
        for r in rows[:6]:
            if str(r.get("SECURITY_CODE") or "") != digits:
                continue
            items.append({
                "report_date": _day(r.get("REPORT_DATE")),
                "ex_dividend_date": _day(r.get("EX_DIVIDEND_DATE")),
                "plan": _clean_text(r.get("IMPL_PLAN_PROFILE"), 120),
                "cash_per_10_shares_cny": _dec(r.get("PRETAX_BONUS_RMB")),
                "progress": _clean_text(r.get("ASSIGN_PROGRESS"), 32),
            })
        if not items:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, "dividend", now),
            "currency": "CNY",
            "items": items,
        }

    # ---- 5. Event risks: earnings forecasts & restricted unlock schedule ----

    def events(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        digits = symbol[:6]
        now = self._clock()
        forecasts = []
        unlocks = []
        try:
            fq = urlencode({
                "reportName": "RPT_PUBLIC_OP_NEWPREDICT",
                "columns": "SECURITY_CODE,REPORT_DATE,NOTICE_DATE,PREDICT_TYPE,PREDICT_CONTENT",
                "filter": f'(SECURITY_CODE="{digits}")',
                "pageNumber": "1", "pageSize": "3",
                "sortTypes": "-1", "sortColumns": "NOTICE_DATE",
            })
            fraw = self._transport("datacenter-web.eastmoney.com", f"/api/data/v1/get?{fq}",
                                   {"Referer": "https://data.eastmoney.com/"})
            for r in _em_datacenter_rows(_parse_json_safe(fraw))[:3]:
                if str(r.get("SECURITY_CODE") or "") != digits:
                    continue
                forecasts.append({
                    "report_date": _day(r.get("REPORT_DATE")),
                    "notice_date": _day(r.get("NOTICE_DATE")),
                    "predict_type": _clean_text(r.get("PREDICT_TYPE"), 32),
                    "content": _clean_text(r.get("PREDICT_CONTENT"), 180),
                })
        except PublicResearchError:
            pass
        try:
            uq = urlencode({
                "reportName": "RPT_LIFT_STAGE",
                "columns": "SECURITY_CODE,FREE_DATE,FREE_SHARES_TYPE,ABLE_FREE_SHARES,LIFT_MARKET_CAP,FREE_RATIO",
                "filter": f'(SECURITY_CODE="{digits}")',
                "pageNumber": "1", "pageSize": "4",
                "sortTypes": "-1", "sortColumns": "FREE_DATE",
            })
            uraw = self._transport("datacenter-web.eastmoney.com", f"/api/data/v1/get?{uq}",
                                   {"Referer": "https://data.eastmoney.com/"})
            for r in _em_datacenter_rows(_parse_json_safe(uraw))[:4]:
                if str(r.get("SECURITY_CODE") or "") != digits:
                    continue
                unlocks.append({
                    "unlock_date": _day(r.get("FREE_DATE")),
                    "share_type": _clean_text(r.get("FREE_SHARES_TYPE"), 64),
                    "unlock_shares": _dec(r.get("ABLE_FREE_SHARES")),
                    "unlock_market_cap_cny": _dec(r.get("LIFT_MARKET_CAP")),
                    "unlock_ratio": _dec(r.get("FREE_RATIO")),
                })
        except PublicResearchError:
            pass
        if not forecasts and not unlocks:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, "events", now),
            "currency": "CNY",
            "forecasts": forecasts,
            "unlocks": unlocks,
        }

    # ---- 6. Industry sector strength (Eastmoney) ----

    def sectors(self) -> dict:
        now = self._clock()
        def _fetch(order: str) -> list[dict]:
            query = urlencode({
                "pn": "1", "pz": "5", "po": order, "np": "1", "fltt": "2",
                "fid": "f3", "fs": "m:90+t:2",
                "fields": "f12,f14,f2,f3,f62,f128",
            })
            raw = self._transport("push2.eastmoney.com", f"/api/qt/clist/get?{query}",
                                  {"Referer": "https://quote.eastmoney.com/"})
            body = _parse_json_safe(raw)
            diff = (body.get("data") or {}).get("diff") if isinstance(body, dict) else None
            if not isinstance(diff, list):
                return []
            out = []
            for r in diff[:5]:
                if not isinstance(r, dict):
                    continue
                name = _clean_text(r.get("f14"), 32)
                chg = _signed_dec(r.get("f3"))
                if not name or chg is None:
                    continue
                out.append({
                    "code": _clean_text(r.get("f12"), 16),
                    "name": name,
                    "change_pct": chg,
                    "main_net_cny": _signed_dec(r.get("f62")),
                    "leader": _clean_text(r.get("f128"), 24),
                })
            return out

        leaders = _fetch("1")
        laggards = _fetch("0")
        if not leaders and not laggards:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, None, "sectors", now),
            "currency": "CNY",
            "leaders": leaders,
            "laggards": laggards,
        }

    # ---- Fallbacks for HiThink company actions (statements / notices / dragon-tiger) ----

    def statement(self, action: str, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        digits = symbol[:6]
        is_quarterly = action.endswith("_quarterly")
        base = action.removesuffix("_quarterly")
        period = "quarterly" if is_quarterly else "annual"
        specs = {
            "a_income": (
                "income", "RPT_DMSK_FN_INCOME",
                "SECURITY_CODE,REPORT_DATE,NOTICE_DATE,TOTAL_OPERATE_INCOME,OPERATE_PROFIT,PARENT_NETPROFIT",
                (("operating_income", "TOTAL_OPERATE_INCOME"),
                 ("operating_profit", "OPERATE_PROFIT"),
                 ("parent_holder_net_profit", "PARENT_NETPROFIT")),
            ),
            "a_balance": (
                "balance", "RPT_DMSK_FN_BALANCE",
                "SECURITY_CODE,REPORT_DATE,NOTICE_DATE,TOTAL_ASSETS,TOTAL_LIABILITIES,TOTAL_EQUITY,MONETARYFUNDS,ACCOUNTS_RECE",
                (("assets_total", "TOTAL_ASSETS"),
                 ("total_debt", "TOTAL_LIABILITIES"),
                 ("holder_equity_total", "TOTAL_EQUITY"),
                 ("cash", "MONETARYFUNDS"),
                 ("accounts_receivable", "ACCOUNTS_RECE")),
            ),
            "a_cash": (
                "cash", "RPT_DMSK_FN_CASHFLOW",
                "SECURITY_CODE,REPORT_DATE,NOTICE_DATE,NETCASH_OPERATE,NETCASH_INVEST,NETCASH_FINANCE",
                (("act_cash_flow_net", "NETCASH_OPERATE"),
                 ("invest_cash_flow_net", "NETCASH_INVEST"),
                 ("financing_cash_flow_net", "NETCASH_FINANCE")),
            ),
        }
        if base not in specs:
            raise PublicResearchError("PUBLIC_ASHARE_INVALID_SCOPE")
        kind, report_name, columns, mapping = specs[base]
        query = urlencode({
            "reportName": report_name,
            "columns": columns,
            "filter": f'(SECURITY_CODE="{digits}")',
            "pageNumber": "1", "pageSize": "12",
            "sortTypes": "-1", "sortColumns": "REPORT_DATE",
        })
        raw = self._transport("datacenter-web.eastmoney.com", f"/api/data/v1/get?{query}",
                              {"Referer": "https://data.eastmoney.com/"})
        now = self._clock()
        rows = _filter_quarter_rows(_em_datacenter_rows(_parse_json_safe(raw)), period)
        items = []
        for r in rows[:5]:
            if str(r.get("SECURITY_CODE") or "") != digits:
                continue
            period_end = _day(r.get("REPORT_DATE"))
            if not period_end:
                continue
            entry = {
                "period_end": period_end,
                "disclosed_date": _day(r.get("NOTICE_DATE")),
                "value_basis": "provider_unconfirmed" if (is_quarterly and kind != "balance") else "reported",
            }
            for target_k, src_k in mapping:
                entry[target_k] = _signed_dec(r.get(src_k))
            items.append(entry)
        if not items:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, kind, now),
            "currency": "CNY",
            "period": period,
            "scope": "consolidated",
            "historical_as_of_verified": False,
            "items": items,
        }

    def studio_statement(self, symbol: str, kind: str) -> dict:
        """A separate FY projection for modelling. Never treat liabilities as debt."""
        _validate_stock_safe(symbol)
        fields = {
            "income": ("TOTAL_OPERATE_INCOME", "OPERATE_INCOME", "OPERATE_COST", "OPERATE_PROFIT",
                       "PARENT_NETPROFIT", "DEDUCT_PARENT_NETPROFIT", "INCOME_TAX", "TOTAL_PROFIT",
                       "RESEARCH_EXPENSE", "SALE_EXPENSE", "MANAGE_EXPENSE", "DILUTED_EPS"),
            "balance": ("TOTAL_ASSETS", "TOTAL_LIABILITIES", "TOTAL_EQUITY", "TOTAL_PARENT_EQUITY",
                        "MINORITY_EQUITY", "MONETARYFUNDS", "INVENTORY", "ACCOUNTS_RECE",
                        "ACCOUNTS_PAYABLE", "CONTRACT_LIAB", "SHORT_LOAN", "LONG_LOAN", "BOND_PAYABLE",
                        "LEASE_LIAB", "NONCURRENT_LIAB_1YEAR", "PREFERRED_SHARES"),
            "cashflow": ("NETCASH_OPERATE", "CONSTRUCT_LONG_ASSET", "BEGIN_CCE", "END_CCE",
                         "NETCASH_INVEST", "NETCASH_FINANCE", "RATE_CHANGE_EFFECT",
                         "FA_IR_DEPR", "IA_AMORTIZE", "LPE_AMORTIZE"),
        }[kind]
        key = ("studio_fy", kind, symbol)
        if self._cache is not None:
            cached = self._cache.get(key)
            if cached is not None:
                return cached
        # A 429 is source-wide backoff, not a reason to try another statement
        # immediately. Cached public snapshots remain available without a read.
        cooldown = "studio:datacenter"
        if self._is_cooling(cooldown):
            raise PublicResearchError("PUBLIC_ASHARE_RATE_LIMIT")
        common = ("SECUCODE", "CURRENCY", "REPORT_DATE", "REPORT_TYPE", "NOTICE_DATE",
                  "UPDATE_DATE", "ORG_TYPE", "SECURITY_NAME_ABBR")
        query = urlencode({
            "reportName": "RPT_F10_FINANCE_G" + kind.upper(), "columns": ",".join(common + fields),
            "filter": f'(SECUCODE="{symbol}")(REPORT_TYPE="年报")',
            "pageNumber": "1", "pageSize": "6", "sortTypes": "-1", "sortColumns": "REPORT_DATE",
        })
        try:
            raw = self._transport("datacenter-web.eastmoney.com", "/api/data/v1/get?" + query,
                                  {"Referer": "https://data.eastmoney.com/"})
        except PublicResearchError as exc:
            if exc.code == "PUBLIC_ASHARE_RATE_LIMIT":
                self._mark(cooldown, False, exc.code)
            raise
        self._mark(cooldown, True)
        now = self._clock()
        today = now.astimezone(CST).date()
        annual = {}
        for row in _em_datacenter_rows(_parse_json_safe(raw)):
            if row.get("SECUCODE") != symbol or row.get("CURRENCY") != "CNY" or row.get("REPORT_TYPE") != "年报":
                continue
            try:
                end, announced, updated = [datetime.strptime(_day(row.get(k)) or "", "%Y-%m-%d").date()
                                           for k in ("REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE")]
            except ValueError:
                continue
            if end.month != 12 or end.day != 31 or not end <= announced <= today or not end <= updated <= today:
                continue
            if end.year in annual:
                annual[end.year] = None
                continue
            values = {k: v for k in fields if (v := _signed_dec(row.get(k))) is not None}
            if values:
                annual[end.year] = {"year": end.year, "period_end": end.isoformat(),
                                    "disclosed_date": announced.isoformat(), "updated": updated.isoformat(),
                                    "org_type": _clean_text(row.get("ORG_TYPE"), 24),
                                    "name": _clean_text(row.get("SECURITY_NAME_ABBR"), 40), "fields": values}
        items = [val for _, val in sorted(annual.items()) if val][-5:]
        if not items:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        result = {**_base_meta(SOURCE_EASTMONEY, symbol, kind, now),
                  "currency": "CNY", "period": "annual", "scope": "consolidated", "items": items}
        if self._cache is not None:
            self._cache.set(key, result, ttl_for("statement", now))
        return result

    def notices(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        digits = symbol[:6]
        query = urlencode({
            "sr": "-1", "page_size": "12", "page_index": "1",
            "ann_type": "A", "client_source": "web", "stock_list": digits,
        })
        raw = self._transport("np-anotice-stock.eastmoney.com", f"/api/security/ann?{query}",
                              {"Referer": "https://data.eastmoney.com/"})
        now = self._clock()
        body = _parse_json_safe(raw)
        listing = (body.get("data") or {}).get("list") if isinstance(body, dict) else None
        if not isinstance(listing, list):
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE")
        items = []
        for row in listing[:12]:
            if not isinstance(row, dict):
                continue
            codes = row.get("codes")
            if not isinstance(codes, list) or not any(
                    isinstance(c, dict) and c.get("stock_code") == digits for c in codes):
                continue
            title = _clean_text(row.get("title_ch") or row.get("title"), 220)
            published_on = _day(row.get("notice_date") or row.get("display_time"))
            ident = row.get("art_code")
            if not title or not published_on or not isinstance(ident, str) or not _NOTICE_ID_RE.fullmatch(ident):
                continue
            items.append({
                "id": ident,
                "title": title,
                "published_on": published_on,
                "url": f"https://data.eastmoney.com/notices/detail/{digits}/{ident}.html",
            })
        if not items:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, "notices", now),
            "items": items,
        }

    def dragon_tiger(self, symbol: str) -> dict:
        _validate_stock_safe(symbol)
        digits = symbol[:6]
        query = urlencode({
            "reportName": "RPT_DAILYBILLBOARD_DETAILSNEW",
            "columns": "SECURITY_CODE,TRADE_DATE,CLOSE_PRICE,CHANGE_RATE,BILLBOARD_NET_AMT,BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT,EXPLANATION",
            "filter": f'(SECURITY_CODE="{digits}")',
            "pageNumber": "1", "pageSize": "5",
            "sortTypes": "-1", "sortColumns": "TRADE_DATE",
        })
        raw = self._transport("datacenter-web.eastmoney.com", f"/api/data/v1/get?{query}",
                              {"Referer": "https://data.eastmoney.com/"})
        now = self._clock()
        rows = _em_datacenter_rows(_parse_json_safe(raw))
        items = []
        latest_date = None
        for r in rows[:5]:
            if str(r.get("SECURITY_CODE") or "") != digits:
                continue
            td = _day(r.get("TRADE_DATE"))
            if not td:
                continue
            if latest_date is None:
                latest_date = td
            if td != latest_date:
                continue
            items.append({
                "range_days": 1,
                "trade_date": td,
                "buy_value": _signed_dec(r.get("BILLBOARD_BUY_AMT")),
                "sell_value": _signed_dec(r.get("BILLBOARD_SELL_AMT")),
                "net_value": _signed_dec(r.get("BILLBOARD_NET_AMT")),
                "org_net_value": None,
                "explanation": _clean_text(r.get("EXPLANATION"), 120),
            })
        if not items:
            raise PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")
        return {
            **_base_meta(SOURCE_EASTMONEY, symbol, "dragon_tiger", now),
            "currency": "CNY",
            "amount_unit": "CNY",
            "board_type": "all",
            "trade_date": latest_date,
            "items": items,
        }

    def query(self, action: str, symbol: str | None = None) -> dict:
        if action == "a_sectors":
            if symbol is not None:
                raise PublicResearchError("PUBLIC_ASHARE_INVALID_SCOPE")
        else:
            _validate_stock_safe(symbol)
        try:
            return self._query(action, symbol)
        except (ValueError, TypeError, AttributeError, ArithmeticError, IndexError, KeyError):
            raise PublicResearchError("PUBLIC_ASHARE_BAD_RESPONSE") from None

    def _query(self, action, symbol):
        cache_category = {
            "a_valuation": "valuation",
            "a_minute": "minute",
            "a_money_flow": "money_flow",
            "a_dividend": "dividend",
            "a_events": "events",
            "a_sectors": "sectors",
            "a_income": "statement",
            "a_balance": "statement",
            "a_cash": "statement",
            "a_income_quarterly": "statement",
            "a_balance_quarterly": "statement",
            "a_cash_quarterly": "statement",
            "a_notices": "notices",
            "a_dragon_tiger": "dragon_tiger",
        }.get(action)
        key = ("res", action, symbol or "")
        if self._cache is not None and cache_category is not None:
            hit = self._cache.get(key)
            if hit is not None:
                return dict(hit)
        if action == "a_valuation":
            result = self.valuation(symbol or "")
        elif action == "a_minute":
            result = self.minute(symbol or "")
        elif action == "a_money_flow":
            result = self.money_flow(symbol or "")
        elif action == "a_dividend":
            result = self.dividend(symbol or "")
        elif action == "a_events":
            result = self.events(symbol or "")
        elif action == "a_sectors":
            result = self.sectors()
        elif action in ("a_income", "a_balance", "a_cash",
                        "a_income_quarterly", "a_balance_quarterly", "a_cash_quarterly"):
            result = self.statement(action, symbol or "")
        elif action == "a_notices":
            result = self.notices(symbol or "")
        elif action == "a_dragon_tiger":
            result = self.dragon_tiger(symbol or "")
        else:
            raise PublicResearchError("PUBLIC_ASHARE_INVALID_SCOPE")
        if self._cache is not None and cache_category is not None and isinstance(result, dict):
            self._cache.set(key, result, ttl_for(cache_category, self._clock()))
        return result
