"""Pure-stdlib A-share multi-frequency K-lines and deep analytics.

Capabilities ported from monitor_stock with zero third-party dependencies:
- Multi-frequency K-lines (1d/1w/1M/1m/5m/15m/30m/60m) with Tencent -> Sina -> Eastmoney fallback
- Technical indicators: MA5/10/20/60/120/250, DIF/DEA/MACD, RSI6/14, ATR14, pctChg
- Triangular volume-weighted chip distribution (profit/trapped ratio, 90%/70% concentration)
- Company profile & executive shareholding changes (SQLite cached, explicit scope note)
- Industry valuation center & peer PE/PB median/percentile (5-day SQLite cache)
- Market limit-up/down sentiment cycle & position guidance (90-day SQLite history)
"""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPSConnection
import json
import math
from pathlib import Path
import re
import sqlite3
import statistics
import time
from urllib.parse import urlencode

from .data.ttl_cache import PUBLIC_DATA_CACHE

_TIMEOUT = 6.0
_MAX_BYTES = 512 * 1024
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BeyondPrice/1.0"
_STOCK_RE = re.compile(r"^([0-9]{6})\.(SH|SZ)$")
_INDEX_MAP = {
    "hs300": ("000300.SH", "sh000300", "1.000300", "沪深300"),
    "zz500": ("000905.SH", "sh000905", "1.000905", "中证500"),
    "sh": ("000001.SH", "sh000001", "1.000001", "上证指数"),
    "sz": ("399001.SZ", "sz399001", "0.399001", "深证成指"),
    "cyb": ("399006.SZ", "sz399006", "0.399006", "创业板指"),
}
_FREQ_MAP = {
    "1d": ("day", "240", "101"), "d": ("day", "240", "101"),
    "1w": ("week", "1200", "102"), "w": ("week", "1200", "102"),
    "1M": ("month", None, "103"), "M": ("month", None, "103"), "m": ("month", None, "103"),
    "1m": ("m1", "1", "1"), "1": ("m1", "1", "1"),
    "5m": ("m5", "5", "5"), "5": ("m5", "5", "5"),
    "15m": ("m15", "15", "15"), "15": ("m15", "15", "15"),
    "30m": ("m30", "30", "30"), "30": ("m30", "30", "30"),
    "60m": ("m60", "60", "60"), "60": ("m60", "60", "60"),
}
_PHASE_LABELS = {
    "freezing": "冰点", "repair": "修复", "advance": "主升",
    "euphoria": "亢奋", "ebb": "退潮", "collapse": "崩塌", "unknown": "未知",
}
_SENTIMENT_POS_MAX = {
    "freezing": 30, "repair": 55, "advance": 80,
    "euphoria": 50, "ebb": 30, "collapse": 15, "unknown": 50,
}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _f(v) -> float | None:
    if v in (None, "", "-", "--"):
        return None
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _norm_symbol(raw: str) -> str:
    s = str(raw or "").strip().upper()
    if s.lower() in _INDEX_MAP:
        return _INDEX_MAP[s.lower()][0]
    m = _STOCK_RE.fullmatch(s)
    if m:
        return s
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) == 6:
        if digits.startswith(("6", "5", "9")):
            return f"{digits}.SH"
        return f"{digits}.SZ"
    raise ValueError(f"invalid symbol: {raw}")


def _to_tx_code(symbol: str) -> str:
    digits, market = symbol.split(".")
    return ("sh" if market == "SH" else "sz") + digits


def _to_em_secid(symbol: str) -> str:
    digits, market = symbol.split(".")
    return ("1." if market == "SH" else "0.") + digits


def _http_get_bytes(host: str, path: str, *, referer: str = "") -> bytes:
    headers = {"User-Agent": _UA, "Accept": "application/json,text/plain,*/*", "Accept-Encoding": "identity"}
    if referer:
        headers["Referer"] = referer
    conn = HTTPSConnection(host, 443, timeout=_TIMEOUT)
    try:
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        if resp.status != 200:
            raise OSError(f"HTTP {resp.status} from {host}")
        raw = resp.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise OSError("response too large")
        return raw
    finally:
        conn.close()


def _http_get_json(host: str, path: str, *, referer: str = ""):
    raw = _http_get_bytes(host, path, referer=referer)
    return json.loads(raw.decode("utf-8", errors="replace"))


def _desk_db(workspace_dir: Path) -> sqlite3.Connection:
    path = Path(workspace_dir) / "stock-desk.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute("""CREATE TABLE IF NOT EXISTS holder_changes (
        code TEXT NOT NULL, holder TEXT, holder_type TEXT, change_type TEXT,
        shares REAL, avg_price REAL, amount REAL, ratio_pct REAL,
        announce_date TEXT, change_date TEXT, fetched_at TEXT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_code ON holder_changes(code, change_date)")
    conn.execute("""CREATE TABLE IF NOT EXISTS industry_val_cache (
        industry_name TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS sentiment_history (
        as_of TEXT PRIMARY KEY, temperature REAL, phase TEXT, zt_count INTEGER,
        zb_count INTEGER, dt_count INTEGER, max_board INTEGER, payload TEXT NOT NULL
    )""")
    return conn


# ---------------------------------------------------------------------------
# Technical Indicators
# ---------------------------------------------------------------------------

def _sma_list(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if n <= 0:
        return out
    acc = 0.0
    for i, v in enumerate(values):
        acc += v
        if i >= n:
            acc -= values[i - n]
        if i >= n - 1:
            out[i] = round(acc / n, 4)
    return out


def _ema_list(values: list[float], n: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (n + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi_list(closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, period + 1)]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, period + 1)]
    avg_g, avg_l = sum(gains) / period, sum(losses) / period
    out[period] = round(100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l), 2)
    for i in range(period + 1, len(closes)):
        ch = closes[i] - closes[i - 1]
        avg_g = (avg_g * (period - 1) + max(ch, 0.0)) / period
        avg_l = (avg_l * (period - 1) + max(-ch, 0.0)) / period
        out[i] = round(100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l), 2)
    return out


def _atr_list(bars: list[dict], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(bars)
    if not bars:
        return out
    trs = []
    for i, b in enumerate(bars):
        h, l = float(b["high"]), float(b["low"])
        tr = h - l if i == 0 else max(h - l, abs(h - float(bars[i - 1]["close"])), abs(l - float(bars[i - 1]["close"])))
        trs.append(tr)
    if len(trs) < period:
        return out
    val = sum(trs[:period]) / period
    out[period - 1] = round(val, 4)
    for i in range(period, len(trs)):
        val = (val * (period - 1) + trs[i]) / period
        out[i] = round(val, 4)
    return out


def enrich_indicators(bars: list[dict]) -> list[dict]:
    """Attach MA5/10/20/60/120/250, DIF/DEA/MACD, RSI6/14, ATR14, pctChg to bars."""
    if not bars:
        return []
    closes = [float(b["close"]) for b in bars]
    ma = {n: _sma_list(closes, n) for n in (5, 10, 20, 60, 120, 250)}
    ema12, ema26 = _ema_list(closes, 12), _ema_list(closes, 26)
    dif = [a - b for a, b in zip(ema12, ema26)]
    dea = _ema_list(dif, 9)
    rsi6 = _rsi_list(closes, 6)
    rsi14 = _rsi_list(closes, 14)
    atr14 = _atr_list(bars, 14)
    enriched = []
    for i, b in enumerate(bars):
        pct = None
        if i > 0 and closes[i - 1] > 0:
            pct = round((closes[i] / closes[i - 1] - 1.0) * 100.0, 2)
        item = dict(b)
        for n in (5, 10, 20, 60, 120, 250):
            item[f"MA{n}"] = ma[n][i]
        item["DIF"] = round(dif[i], 4)
        item["DEA"] = round(dea[i], 4)
        item["MACD"] = round((dif[i] - dea[i]) * 2.0, 4)
        item["RSI6"] = rsi6[i]
        item["RSI14"] = rsi14[i]
        item["ATR14"] = atr14[i]
        item["pctChg"] = pct
        enriched.append(item)
    return enriched


# ---------------------------------------------------------------------------
# Multi-Frequency K-Lines (Tencent -> Sina -> Eastmoney)
# ---------------------------------------------------------------------------

def _fetch_tx_klines(symbol: str, freq: str, limit: int) -> list[dict]:
    tx_code = _to_tx_code(symbol)
    tx_freq = _FREQ_MAP[freq][0]
    if tx_freq in ("day", "week", "month"):
        path = f"/appstock/app/fqkline/get?param={tx_code},{tx_freq},,,{limit},qfq"
        data = _http_get_json("web.ifzq.gtimg.cn", path, referer="https://gu.qq.com/")
        node = (data.get("data") or {}).get(tx_code) or {}
        rows = node.get(f"qfq{tx_freq}") or node.get(tx_freq) or []
    else:
        path = f"/appstock/app/kline/mkline?param={tx_code},{tx_freq},,{limit}"
        data = _http_get_json("ifzq.gtimg.cn", path, referer="https://gu.qq.com/")
        node = (data.get("data") or {}).get(tx_code) or {}
        rows = node.get(tx_freq) or []
    out = []
    for r in rows:
        if not isinstance(r, list) or len(r) < 6:
            continue
        o, c, h, l, v = _f(r[1]), _f(r[2]), _f(r[3]), _f(r[4]), _f(r[5])
        if None in (o, c, h, l):
            continue
        raw_d = str(r[0])
        if len(raw_d) == 12 and raw_d.isdigit():
            dt = f"{raw_d[:4]}-{raw_d[4:6]}-{raw_d[6:8]} {raw_d[8:10]}:{raw_d[10:12]}"
        else:
            dt = raw_d[:10]
        amt = _f(r[8]) if len(r) > 8 and not isinstance(r[8], dict) else None
        out.append({"date": dt, "open": o, "close": c, "high": h, "low": l, "volume": v or 0.0, "amount": amt})
    return out


def _fetch_sina_klines(symbol: str, freq: str, limit: int) -> list[dict]:
    scale = _FREQ_MAP[freq][1]
    if not scale:
        return []
    tx_code = _to_tx_code(symbol)
    path = f"/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={tx_code}&scale={scale}&ma=no&datalen={limit}"
    data = _http_get_json("quotes.sina.cn", path, referer="https://finance.sina.com.cn/")
    if not isinstance(data, list):
        return []
    out = []
    for r in data:
        if not isinstance(r, dict):
            continue
        o, c, h, l, v = _f(r.get("open")), _f(r.get("close")), _f(r.get("high")), _f(r.get("low")), _f(r.get("volume"))
        if None in (o, c, h, l):
            continue
        out.append({"date": str(r.get("day") or "")[:16], "open": o, "close": c, "high": h, "low": l,
                    "volume": v or 0.0, "amount": None})
    return out


def _fetch_em_klines(symbol: str, freq: str, limit: int) -> list[dict]:
    klt = _FREQ_MAP[freq][2]
    secid = _to_em_secid(symbol)
    qs = urlencode({
        "secid": secid, "klt": klt, "fqt": "1", "lmt": str(limit),
        "end": "20500101", "fields1": "f1,f2,f3",
        "fields2": "f51,f52,f53,f54,f55,f56,f57",
    })
    data = _http_get_json("push2his.eastmoney.com", "/api/qt/stock/kline/get?" + qs,
                          referer="https://quote.eastmoney.com/")
    rows = ((data.get("data") or {}).get("klines")) or []
    out = []
    for line in rows:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        o, c, h, l, v = _f(parts[1]), _f(parts[2]), _f(parts[3]), _f(parts[4]), _f(parts[5])
        amt = _f(parts[6]) if len(parts) > 6 else None
        if None in (o, c, h, l):
            continue
        out.append({"date": parts[0], "open": o, "close": c, "high": h, "low": l, "volume": v or 0.0, "amount": amt})
    return out


def fetch_klines(symbol: str, frequency: str = "1d", limit: int = 320, *, transport=None) -> dict:
    """Fetch multi-frequency qfq K-lines with ordered fallback and indicators."""
    sym = _norm_symbol(symbol)
    freq = str(frequency or "1d").strip()
    if freq not in _FREQ_MAP:
        raise ValueError(f"unsupported frequency: {freq}")
    limit = max(20, min(int(limit or 320), 640))
    cache_key = f"kline:{sym}:{freq}:{limit}"
    policy = "daily" if freq in ("1d", "d", "1w", "w", "1M", "M", "m") else "minute"
    if transport is None:
        cached = PUBLIC_DATA_CACHE.get(cache_key)
        if cached is not None:
            return cached

    if transport is not None:
        bars = enrich_indicators(transport(sym, freq, limit))
        return {"ok": True, "symbol": sym, "frequency": freq, "source": "injected", "bars": bars, "retrieved_at": _utc_iso()}

    errors = []
    for source, fn in (("Tencent_Public", _fetch_tx_klines), ("Sina_Public", _fetch_sina_klines), ("Eastmoney_Public", _fetch_em_klines)):
        try:
            bars = fn(sym, freq, limit)
            if bars:
                result = {
                    "ok": True, "symbol": sym, "frequency": freq, "source": source,
                    "bars": enrich_indicators(bars), "count": len(bars), "retrieved_at": _utc_iso(),
                }
                PUBLIC_DATA_CACHE.set(cache_key, result, policy)
                return result
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{source}: {exc}")
    return {"ok": False, "symbol": sym, "frequency": freq, "bars": [], "error": "; ".join(errors) or "no data"}


# ---------------------------------------------------------------------------
# Triangular Volume-Decay Chip Distribution
# ---------------------------------------------------------------------------

def compute_chip_distribution(symbol: str, bars: list[dict] | None = None, *, bins: int = 80) -> dict:
    """Compute volume/turnover-decayed triangular chip cost distribution."""
    sym = _norm_symbol(symbol)
    if bars is None:
        res = fetch_klines(sym, "1d", 250)
        bars = res.get("bars") or []
    clean = [b for b in bars[-250:] if _f(b.get("close")) and _f(b.get("high")) and _f(b.get("low"))]
    if len(clean) < 10:
        return {"ok": False, "symbol": sym, "error": "K线数量不足，无法计算筹码分布"}

    lo_all = min(float(b["low"]) for b in clean)
    hi_all = max(float(b["high"]) for b in clean)
    if hi_all <= lo_all:
        return {"ok": False, "symbol": sym, "error": "价格区间为零"}

    bins = max(20, min(int(bins), 150))
    step = (hi_all - lo_all) / bins
    chips = [0.0] * bins
    vols = [max(_f(b.get("volume")) or 0.0, 0.0) for b in clean]
    avg_vol = (sum(vols) / len(vols)) or 1.0

    for b, vol in zip(clean, vols):
        # Decay proxy: higher relative volume turns over a larger fraction of prior chips.
        turnover_frac = max(0.005, min(0.18, (vol / avg_vol) * 0.025))
        chips = [c * (1.0 - turnover_frac) for c in chips]
        h, l, c = float(b["high"]), float(b["low"]), float(b["close"])
        mid = (h + l + 2.0 * c) / 4.0
        span = max(h - l, step)
        weights = []
        for i in range(bins):
            px = lo_all + (i + 0.5) * step
            if px < l - step or px > h + step:
                weights.append(0.0)
            elif px <= mid:
                weights.append(max(0.0, (px - (l - step)) / max(mid - (l - step), step)))
            else:
                weights.append(max(0.0, ((h + step) - px) / max((h + step) - mid, step)))
        w_sum = sum(weights)
        if w_sum > 0:
            for i in range(bins):
                chips[i] += turnover_frac * (weights[i] / w_sum)

    total = sum(chips) or 1.0
    probs = [c / total for c in chips]
    current_price = float(clean[-1]["close"])
    profit_ratio = sum(p for i, p in enumerate(probs) if lo_all + (i + 0.5) * step < current_price) * 100.0
    avg_cost = sum((lo_all + (i + 0.5) * step) * p for i, p in enumerate(probs))

    def _cost_band(pct: float) -> tuple[float, float, float]:
        tail = (1.0 - pct) / 2.0
        cum, low_p, high_p = 0.0, lo_all, hi_all
        got_low = False
        for i, p in enumerate(probs):
            cum += p
            px = lo_all + (i + 0.5) * step
            if not got_low and cum >= tail:
                low_p, got_low = px, True
            if cum >= 1.0 - tail:
                high_p = px
                break
        conc = (high_p - low_p) / max(high_p + low_p, 1e-9) * 100.0
        return round(low_p, 2), round(high_p, 2), round(conc, 2)

    l90, h90, c90 = _cost_band(0.90)
    l70, h70, c70 = _cost_band(0.70)
    dist = [
        {
            "price": round(lo_all + (i + 0.5) * step, 2),
            "weight": round(p * 100.0, 3),
            "type": "profit" if lo_all + (i + 0.5) * step < current_price else "trapped",
        }
        for i, p in enumerate(probs) if p > 0.0005
    ]
    return {
        "ok": True, "symbol": sym, "current_price": round(current_price, 2),
        "average_cost": round(avg_cost, 2),
        "profit_ratio": round(profit_ratio, 2),
        "trapped_ratio": round(100.0 - profit_ratio, 2),
        "cost_range_90": f"{l90:.2f} - {h90:.2f}",
        "concentration_90": c90,
        "cost_range_70": f"{l70:.2f} - {h70:.2f}",
        "concentration_70": c70,
        "distribution": dist,
    }


# ---------------------------------------------------------------------------
# Company Profile & Executive Shareholding Changes
# ---------------------------------------------------------------------------

def fetch_company_profile_and_holders(workspace_dir: Path, symbol: str, days: int = 90) -> dict:
    sym = _norm_symbol(symbol)
    code6 = sym.split(".")[0]
    profile = {"symbol": sym, "name": "", "industry": "", "pe_ttm": None, "pb": None, "market_cap_yi": None, "float_cap_yi": None}
    try:
        qs = urlencode({
            "secid": _to_em_secid(sym),
            "fields": "f57,f58,f116,f117,f127,f162,f167,f186,f187",
        })
        data = _http_get_json("push2.eastmoney.com", "/api/qt/stock/get?" + qs, referer="https://quote.eastmoney.com/")
        d = data.get("data") or {}
        if d:
            profile.update({
                "name": str(d.get("f58") or ""),
                "industry": str(d.get("f127") or ""),
                "market_cap_yi": round((_f(d.get("f116")) or 0) / 1e8, 2) if _f(d.get("f116")) else None,
                "float_cap_yi": round((_f(d.get("f117")) or 0) / 1e8, 2) if _f(d.get("f117")) else None,
                "pe_ttm": round(_f(d.get("f162")) / 100.0, 2) if _f(d.get("f162")) else None,
                "pb": round(_f(d.get("f167")) / 100.0, 2) if _f(d.get("f167")) else None,
                "gross_margin_pct": round(_f(d.get("f186")) / 100.0, 2) if _f(d.get("f186")) else None,
                "net_margin_pct": round(_f(d.get("f187")) / 100.0, 2) if _f(d.get("f187")) else None,
            })
    except (OSError, ValueError, KeyError, TypeError):
        pass

    rows = []
    now_str = _utc_iso()
    try:
        qs = urlencode({
            "sortColumns": "CHANGE_DATE", "sortTypes": "-1", "pageSize": "30", "pageNumber": "1",
            "reportName": "RPT_EXECUTIVE_HOLD_DETAILS",
            "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,CHANGE_DATE,PERSON_NAME,CHANGE_SHARES,AVERAGE_PRICE,CHANGE_AFTER_HOLDNUM,POSITION_NAME",
            "filter": f'(SECURITY_CODE="{code6}")',
        })
        data = _http_get_json("datacenter-web.eastmoney.com", "/api/data/v1/get?" + qs,
                              referer="https://data.eastmoney.com/")
        raw_rows = ((data.get("result") or {}).get("data")) or []
        for r in raw_rows:
            sh = _f(r.get("CHANGE_SHARES")) or 0.0
            rows.append({
                "holder": str(r.get("PERSON_NAME") or ""),
                "holder_type": str(r.get("POSITION_NAME") or "董监高"),
                "change_type": "增持" if sh > 0 else "减持" if sh < 0 else "变动",
                "shares": sh,
                "avg_price": _f(r.get("AVERAGE_PRICE")),
                "amount": round(abs(sh) * (_f(r.get("AVERAGE_PRICE")) or 0.0), 2) if _f(r.get("AVERAGE_PRICE")) else None,
                "change_date": str(r.get("CHANGE_DATE") or "")[:10],
            })
        if rows:
            with closing(_desk_db(workspace_dir)) as conn, conn:
                conn.execute("DELETE FROM holder_changes WHERE code=?", (code6,))
                conn.executemany(
                    "INSERT INTO holder_changes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [(code6, r["holder"], r["holder_type"], r["change_type"], r["shares"], r["avg_price"],
                      r["amount"], None, r["change_date"], r["change_date"], now_str) for r in rows],
                )
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        with closing(_desk_db(workspace_dir)) as conn:
            cached = conn.execute(
                "SELECT holder, holder_type, change_type, shares, avg_price, amount, change_date "
                "FROM holder_changes WHERE code=? ORDER BY change_date DESC LIMIT 30", (code6,),
            ).fetchall()
            rows = [
                {"holder": r[0], "holder_type": r[1], "change_type": r[2], "shares": r[3],
                 "avg_price": r[4], "amount": r[5], "change_date": r[6]}
                for r in cached
            ]

    cutoff = (date.today() - timedelta(days=max(1, int(days)))).isoformat()
    recent = [r for r in rows if (r.get("change_date") or "") >= cutoff]
    inc = sum(abs(r["shares"] or 0.0) for r in recent if r["change_type"] == "增持")
    dec = sum(abs(r["shares"] or 0.0) for r in recent if r["change_type"] == "减持")
    return {
        "ok": True, "symbol": sym, "profile": profile,
        "holders": {
            "days": days, "rows": recent[:15], "count": len(recent),
            "increase_shares": inc, "decrease_shares": dec,
            "scope_note": "仅覆盖董监高及相关人员增减持，不含大股东；数据来自公开披露。",
        },
        "retrieved_at": now_str,
    }


# ---------------------------------------------------------------------------
# Industry Valuation Center & Percentile (5-day SQLite Cache)
# ---------------------------------------------------------------------------

def compute_industry_valuation(workspace_dir: Path, symbol: str) -> dict:
    sym = _norm_symbol(symbol)
    prof = fetch_company_profile_and_holders(workspace_dir, sym, days=30).get("profile") or {}
    industry = prof.get("industry") or ""
    pe_self, pb_self = prof.get("pe_ttm"), prof.get("pb")
    if not industry:
        return {"ok": False, "symbol": sym, "error": "暂未获取到所属行业"}

    ttl = 5 * 86400
    with closing(_desk_db(workspace_dir)) as conn:
        row = conn.execute("SELECT payload, updated_at FROM industry_val_cache WHERE industry_name=?", (industry,)).fetchone()
        if row and (time.time() - float(row[1])) < ttl:
            cached = json.loads(row[0])
            return _with_percentiles(sym, industry, pe_self, pb_self, cached)

    pe_list, pb_list = [], []
    try:
        qs = urlencode({
            "pn": "1", "pz": "100", "po": "1", "np": "1", "fltt": "2", "invt": "2",
            "fs": "m:90+t:2+f:!50", "fields": "f12,f14",
        })
        boards = ((_http_get_json("push2.eastmoney.com", "/api/qt/clist/get?" + qs).get("data") or {}).get("diff")) or []
        board_code = next((b.get("f12") for b in boards if str(b.get("f14") or "").strip() == industry), None)
        if board_code:
            pqs = urlencode({
                "pn": "1", "pz": "200", "po": "1", "np": "1", "fltt": "2", "invt": "2",
                "fs": f"b:{board_code}+f:!50", "fields": "f12,f14,f9,f23",
            })
            peers = ((_http_get_json("push2.eastmoney.com", "/api/qt/clist/get?" + pqs).get("data") or {}).get("diff")) or []
            for p in peers:
                pe, pb = _f(p.get("f9")), _f(p.get("f23"))
                if pe is not None and 0 < pe <= 400:
                    pe_list.append(pe)
                if pb is not None and 0 < pb <= 60:
                    pb_list.append(pb)
    except (OSError, ValueError, KeyError, TypeError):
        pass

    if not pe_list and not pb_list:
        return {
            "ok": False, "symbol": sym, "industry": industry,
            "pe_ttm": pe_self, "pb": pb_self, "error": "行业成分股估值样本暂不可用",
        }

    def _trimmed(vals: list[float]) -> float | None:
        s = sorted(vals)
        if not s:
            return None
        cut = int(len(s) * 0.05)
        core = s[cut:len(s) - cut] if len(s) - 2 * cut >= 3 else s
        return round(sum(core) / len(core), 2)

    stats = {
        "industry": industry,
        "pe_median": round(statistics.median(pe_list), 2) if pe_list else None,
        "pe_trimmed": _trimmed(pe_list),
        "pe_count": len(pe_list),
        "pb_median": round(statistics.median(pb_list), 2) if pb_list else None,
        "pb_trimmed": _trimmed(pb_list),
        "pb_count": len(pb_list),
        "pe_samples": sorted(pe_list)[:200],
        "pb_samples": sorted(pb_list)[:200],
        "updated_at": _utc_iso(),
    }
    with closing(_desk_db(workspace_dir)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO industry_val_cache VALUES (?,?,?)",
                     (industry, json.dumps(stats, ensure_ascii=False), time.time()))
    return _with_percentiles(sym, industry, pe_self, pb_self, stats)


def _with_percentiles(sym: str, industry: str, pe_self, pb_self, stats: dict) -> dict:
    def _pct(val, samples):
        if val is None or not samples:
            return None
        return round(sum(1 for x in samples if x <= val) / len(samples) * 100.0, 1)

    return {
        "ok": True, "symbol": sym, "industry": industry,
        "pe_ttm": pe_self, "pb": pb_self,
        "pe_median": stats.get("pe_median"), "pe_trimmed": stats.get("pe_trimmed"),
        "pe_count": stats.get("pe_count"), "pe_percentile": _pct(pe_self, stats.get("pe_samples") or []),
        "pb_median": stats.get("pb_median"), "pb_trimmed": stats.get("pb_trimmed"),
        "pb_count": stats.get("pb_count"), "pb_percentile": _pct(pb_self, stats.get("pb_samples") or []),
        "updated_at": stats.get("updated_at"),
    }


# ---------------------------------------------------------------------------
# Market & Stock Sentiment Cycle
# ---------------------------------------------------------------------------

def _clip(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(v)))


def _fetch_em_pool(kind: str, yyyymmdd: str) -> list[dict] | None:
    paths = {
        "zt": "getTopicZTPool",
        "zb": "getTopicZBPool",
        "dt": "getTopicDTPool",
    }
    if kind not in paths:
        return None
    qs = urlencode({"ut": "7eea3edcaed734bea9cbfc24409ed989", "dpt": "wz.ztzt",
                    "Pageindex": "0", "pagesize": "300", "sort": "fbt:asc", "date": yyyymmdd})
    data = _http_get_json("push2ex.eastmoney.com", f"/{paths[kind]}?{qs}", referer="https://quote.eastmoney.com/")
    d = data.get("data")
    if not isinstance(d, dict):
        return []
    return list(d.get("pool") or [])


def fetch_market_sentiment(workspace_dir: Path, trade_date: str | None = None) -> dict:
    """Fetch limit-up/broken/limit-down pools, compute temperature & 6-phase cycle."""
    day = (trade_date or date.today().isoformat()).replace("-", "")
    iso_day = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
    cache_key = f"sentiment:{iso_day}"
    cached = PUBLIC_DATA_CACHE.get(cache_key)
    if cached is not None:
        return cached

    zt = zb = dt = None
    for offset in range(0, 5):
        probe_d = (date.fromisoformat(iso_day) - timedelta(days=offset))
        if probe_d.weekday() >= 5:
            continue
        ymd = probe_d.strftime("%Y%m%d")
        try:
            z = _fetch_em_pool("zt", ymd)
            b = _fetch_em_pool("zb", ymd)
            d = _fetch_em_pool("dt", ymd)
            if (z or b or d):
                zt, zb, dt, iso_day = z or [], b or [], d or [], probe_d.isoformat()
                break
        except (OSError, ValueError, KeyError, TypeError):
            break

    if zt is None and zb is None and dt is None:
        with closing(_desk_db(workspace_dir)) as conn:
            row = conn.execute("SELECT payload FROM sentiment_history ORDER BY as_of DESC LIMIT 1").fetchone()
            if row:
                data = json.loads(row[0])
                data["stale"] = True
                return data
        return {"ok": False, "phase": "unknown", "phase_label": "未知", "temperature": 0.5,
                "max_position_pct": 50, "error": "涨跌停池暂不可用"}

    zt_c, zb_c, dt_c = len(zt or []), len(zb or []), len(dt or [])
    boards = [int(_f(r.get("lbc")) or 1) for r in (zt or [])]
    max_board = max(boards) if boards else 0
    lianban = sum(1 for b in boards if b >= 2)
    ind_cnt: dict[str, dict] = {}
    for r in (zt or []):
        name = str(r.get("hybk") or "").strip()
        if name:
            slot = ind_cnt.setdefault(name, {"name": name, "zt_count": 0, "max_board": 0})
            slot["zt_count"] += 1
            slot["max_board"] = max(slot["max_board"], int(_f(r.get("lbc")) or 1))
    attempts = zt_c + zb_c
    seal_rate = (zt_c / attempts) if attempts else 0.0
    zb_rate = (zb_c / attempts) if attempts else 0.0

    temp = _clip(
        0.30 * _clip(zt_c / 90.0)
        + 0.20 * seal_rate
        + 0.20 * _clip(max_board / 6.0)
        + 0.16 * _clip(lianban / 22.0)
        + 0.14 * (1.0 - _clip(dt_c / 25.0))
        - 0.12 * _clip(zb_rate / 0.45)
    )

    if dt_c >= 40:
        phase, reason = "collapse", f"跌停 {dt_c} 家，系统性风险偏高，建议防守"
    elif zb_rate >= 0.40 and temp >= 0.45:
        phase, reason = "ebb", f"炸板率 {zb_rate:.0%}，高位分歧明显"
    elif dt_c >= 12 and temp < 0.50:
        phase, reason = "ebb", f"跌停 {dt_c} 家且赚钱效应转弱"
    elif temp < 0.22:
        phase, reason = "freezing", f"情绪温度 {temp:.0%}，涨停 {zt_c} 家，交投冰点"
    elif temp < 0.42:
        phase, reason = "repair", f"情绪温度 {temp:.0%}，赚钱效应逐步修复"
    elif temp < 0.68:
        phase, reason = "advance", f"情绪温度 {temp:.0%}，涨停 {zt_c} 家，主升接力阶段"
    else:
        phase, reason = "euphoria", f"情绪温度 {temp:.0%}，涨停 {zt_c} 家、最高 {max_board} 板，留意退潮风险"

    hot = sorted(ind_cnt.values(), key=lambda x: (x["zt_count"], x["max_board"]), reverse=True)[:8]
    result = {
        "ok": True, "as_of": iso_day, "temperature": round(temp, 3),
        "phase": phase, "phase_label": _PHASE_LABELS[phase], "phase_reason": reason,
        "max_position_pct": _SENTIMENT_POS_MAX[phase],
        "metrics": {
            "zt_count": zt_c, "zb_count": zb_c, "dt_count": dt_c,
            "seal_rate": round(seal_rate, 3), "zb_rate": round(zb_rate, 3),
            "max_board": max_board, "lianban_count": lianban,
        },
        "hot_industries": hot,
        "scope_note": "仅统计涨停/炸板/跌停池反映题材情绪热度，不代表指数绝对方向。",
    }
    with closing(_desk_db(workspace_dir)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO sentiment_history VALUES (?,?,?,?,?,?,?,?)",
                     (iso_day, result["temperature"], phase, zt_c, zb_c, dt_c, max_board, json.dumps(result, ensure_ascii=False)))
        conn.execute("DELETE FROM sentiment_history WHERE as_of NOT IN (SELECT as_of FROM sentiment_history ORDER BY as_of DESC LIMIT 90)")
    PUBLIC_DATA_CACHE.set(cache_key, result, "sectors")
    return result


def compute_stock_sentiment(symbol: str, bars: list[dict]) -> dict:
    """Compute relay heat / consecutive limit-up streak from daily K-lines."""
    sym = _norm_symbol(symbol)
    if not bars or len(bars) < 10:
        return {"ok": False, "symbol": sym, "limit_up_streak": 0, "heat": 0.0}
    digits = sym.split(".")[0]
    limit_pct = 19.5 if digits.startswith(("30", "68")) else 9.7
    streak = 0
    for b in reversed(bars):
        pct = _f(b.get("pctChg"))
        if pct is not None and pct >= limit_pct - 0.5:
            streak += 1
        else:
            break
    recent = bars[-20:]
    up_days = sum(1 for b in recent if (_f(b.get("pctChg")) or 0) > 0)
    heat = _clip(streak * 0.25 + (up_days / len(recent)) * 0.5)
    return {
        "ok": True, "symbol": sym, "limit_up_streak": streak,
        "up_days_20": up_days, "heat": round(heat, 3), "relay": streak >= 2,
    }
