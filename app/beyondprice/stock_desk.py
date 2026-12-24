"""Pure-stdlib A-share trade ledger, 4-pool allocation, risk guard, sell targets,
time-stop with expiring waivers, background monitor daemon, and webhook alerts.

Uses stock-desk.sqlite3 inside the workspace directory. Zero third-party deps.
"""
from __future__ import annotations

import base64
from collections import deque
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
from http.client import HTTPSConnection
import json
import math
from pathlib import Path
import sqlite3
from threading import Event, Lock, Thread
import time
from urllib.parse import quote_plus, urlsplit

from .data.ttl_cache import is_ashare_trading_now
from .stock_analytics import compute_chip_distribution, compute_industry_valuation, fetch_klines, fetch_market_sentiment
from .stock_backtest import LOT_SIZE, StockStrategyStore, calc_ashare_fee, eval_signal_expr

# ---------------------------------------------------------------------------
# 4-Pool & Risk Configuration
# ---------------------------------------------------------------------------
POOL_META = {
    "dividend": {"label": "股息红利", "target_pct": 25.0, "min_pct": 15.0, "max_pct": 35.0, "max_positions": 5, "max_single_pct": 15.0, "allow_add": True},
    "value": {"label": "低估价值", "target_pct": 25.0, "min_pct": 15.0, "max_pct": 35.0, "max_positions": 5, "max_single_pct": 15.0, "allow_add": True},
    "long_track": {"label": "长赛道成长", "target_pct": 20.0, "min_pct": 10.0, "max_pct": 30.0, "max_positions": 4, "max_single_pct": 12.0, "allow_add": True},
    "catalyst": {"label": "催化波段", "target_pct": 15.0, "min_pct": 0.0, "max_pct": 20.0, "max_positions": 4, "max_single_pct": 8.0, "allow_add": False},
}
CASH_MIN_PCT = 10.0
CASH_TARGET_PCT = 15.0
MAX_SINGLE_WEIGHT_PCT = 35.0
MAX_INDUSTRY_WEIGHT_PCT = 50.0
VOL_TARGET_ANNUAL = 0.20
MAX_DD_LIMIT_PCT = 15.0
MAX_OVERRIDE_DAYS = 30
_PHASE_TIME_STOP_SCALE = {
    "collapse": 0.5, "ebb": 0.75, "freezing": 1.0,
    "repair": 1.5, "advance": 0.75, "euphoria": 0.5, "unknown": 1.0,
}


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _f(v, default=None):
    try:
        if v in (None, ""):
            return default
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def _norm_side(raw: str) -> str | None:
    m = {"buy": "buy", "b": "buy", "买入": "buy", "买": "buy", "加仓": "buy", "建仓": "buy",
         "sell": "sell", "s": "sell", "卖出": "sell", "卖": "sell", "减仓": "sell", "清仓": "sell", "止盈": "sell", "止损": "sell"}
    return m.get(str(raw or "").strip().lower())


def _norm_symbol(raw: str) -> str:
    s = str(raw or "").strip().upper()
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) == 6:
        if s.endswith(".SH") or digits.startswith(("6", "5", "9")):
            return f"{digits}.SH"
        return f"{digits}.SZ"
    raise ValueError(f"无效股票代码: {raw}")


# ---------------------------------------------------------------------------
# Pure-stdlib Webhook Notifications (DingTalk HMAC-SHA256 / Feishu / WeCom)
# ---------------------------------------------------------------------------

def _dingtalk_signed_url(webhook_url: str, secret: str) -> str:
    if not secret:
        return webhook_url
    ts = str(round(time.time() * 1000))
    to_sign = f"{ts}\n{secret}"
    sig = base64.b64encode(hmac.new(secret.encode("utf-8"), to_sign.encode("utf-8"), hashlib.sha256).digest()).decode("utf-8")
    sep = "&" if "?" in webhook_url else "?"
    return f"{webhook_url}{sep}timestamp={ts}&sign={quote_plus(sig)}"


def _post_webhook_json(url: str, payload: dict, timeout: float = 8.0) -> dict:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return {"ok": False, "error": "仅支持 HTTPS webhook 地址"}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    conn = HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=timeout)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        raw = resp.read(65536).decode("utf-8", errors="replace")
        if resp.status >= 400:
            return {"ok": False, "error": f"HTTP {resp.status}"}
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        return {"ok": True, "response": data}
    except OSError as exc:
        return {"ok": False, "error": str(exc)[:160]}
    finally:
        conn.close()


def send_webhook(channel: str, webhook_url: str, title: str, text: str, secret: str = "") -> dict:
    ch = str(channel or "dingtalk").strip().lower()
    url = str(webhook_url or "").strip()
    if not url:
        return {"ok": False, "error": "webhook 地址为空"}
    if ch == "dingtalk":
        res = _post_webhook_json(_dingtalk_signed_url(url, secret.strip()),
                                 {"msgtype": "markdown", "markdown": {"title": title, "text": text}})
        if res.get("ok") and int((res.get("response") or {}).get("errcode", 0) or 0) != 0:
            return {"ok": False, "error": str((res.get("response") or {}).get("errmsg") or "dingtalk error")}
        return res
    if ch == "feishu":
        target = url
        if secret.strip():
            ts = str(round(time.time()))
            sig = base64.b64encode(hmac.new(secret.strip().encode("utf-8"), f"{ts}\n{secret.strip()}".encode("utf-8"), hashlib.sha256).digest()).decode("utf-8")
            target = f"{url}{'&' if '?' in url else '?'}timestamp={ts}&sign={quote_plus(sig)}"
        return _post_webhook_json(target, {
            "msg_type": "interactive",
            "card": {"config": {"wide_screen_mode": True},
                     "header": {"title": {"tag": "plain_text", "content": title}, "template": "blue"},
                     "elements": [{"tag": "markdown", "content": text}]},
        })
    if ch == "wecom":
        return _post_webhook_json(url, {"msgtype": "markdown", "markdown": {"content": f"### {title}\n{text}"}})
    return {"ok": False, "error": f"不支持的通知渠道: {ch}"}


def in_quiet_hours(settings: dict, now: datetime | None = None) -> bool:
    if not settings.get("quiet_hours_enabled"):
        return False
    def _mins(txt, fallback):
        try:
            hh, mm = str(txt or fallback).split(":")[:2]
            return int(hh) * 60 + int(mm)
        except ValueError:
            return fallback
    start = _mins(settings.get("quiet_hours_start"), 23 * 60)
    end = _mins(settings.get("quiet_hours_end"), 7 * 60)
    if start == end:
        return False
    cur = now or datetime.now()
    m = cur.hour * 60 + cur.minute
    return (start <= m < end) if start < end else (m >= start or m < end)


# ---------------------------------------------------------------------------
# Pure Quant Calculations (Allocation, Risk Guard, Sell Targets, Time-Stop)
# ---------------------------------------------------------------------------

def compute_allocation(holdings: list[dict], total_capital: float, available_cash: float | None = None) -> dict:
    if total_capital <= 0 and (available_cash is None or available_cash <= 0):
        return {"ok": False, "error": "总资金未设置"}
    by_pool = {k: {"value": 0.0, "count": 0, "largest": 0.0} for k in POOL_META}
    mv = 0.0
    unclassified_v = 0.0
    unclassified_c = 0
    for h in holdings:
        sh = int(_f(h.get("shares"), 0) or 0)
        if sh <= 0:
            continue
        px = _f(h.get("price")) or _f(h.get("cost")) or 0.0
        val = sh * px
        mv += val
        p = str(h.get("pool") or "").strip()
        if p in by_pool:
            by_pool[p]["value"] += val
            by_pool[p]["count"] += 1
            by_pool[p]["largest"] = max(by_pool[p]["largest"], val)
        else:
            unclassified_v += val
            unclassified_c += 1
    total = (mv + max(0.0, available_cash)) if available_cash is not None else total_capital
    basis = "total_assets" if available_cash is not None else "capital"
    if total <= 0:
        return {"ok": False, "error": "账户总资产为零"}

    pools_out = []
    issues = []
    for k, meta in POOL_META.items():
        b = by_pool[k]
        pct = b["value"] / total * 100.0
        largest_pct = b["largest"] / total * 100.0
        status = "under" if pct < meta["min_pct"] else "over" if pct > meta["max_pct"] else "in_band"
        pools_out.append({
            "pool": k, "label": meta["label"], "target_pct": meta["target_pct"],
            "min_pct": meta["min_pct"], "max_pct": meta["max_pct"],
            "actual_pct": round(pct, 2), "diff_pp": round(pct - meta["target_pct"], 2),
            "value": round(b["value"], 2), "count": b["count"], "max_positions": meta["max_positions"],
            "max_single_pct": meta["max_single_pct"], "largest_single_pct": round(largest_pct, 2), "status": status,
        })
        if b["count"] > meta["max_positions"]:
            issues.append(f"{meta['label']} 持有 {b['count']} 只，超过上限 {meta['max_positions']} 只")
        if largest_pct > meta["max_single_pct"]:
            issues.append(f"{meta['label']} 单票占比 {largest_pct:.1f}%，超过上限 {meta['max_single_pct']:.1f}%")
    cash_val = max(0.0, available_cash) if available_cash is not None else max(0.0, total - mv)
    cash_pct = cash_val / total * 100.0
    if cash_pct < CASH_MIN_PCT:
        issues.append(f"现金占比 {cash_pct:.1f}% 低于下限 {CASH_MIN_PCT:.0f}%")
    if unclassified_c > 0:
        issues.append(f"有 {unclassified_c} 只持仓尚未归入四池")
    return {
        "ok": True, "valuation_basis": basis, "total_assets": round(total, 2),
        "market_value": round(mv, 2), "available_cash": round(cash_val, 2),
        "cash_pct": round(cash_pct, 2), "cash_target_pct": CASH_TARGET_PCT, "cash_min_pct": CASH_MIN_PCT,
        "unclassified": {"count": unclassified_c, "value": round(unclassified_v, 2)},
        "pools": pools_out, "issues": issues,
    }


def _pool_gate_check(pool: str, post_weight_pct: float, post_count: int, is_add: bool, cash_after_pct: float | None) -> list[dict]:
    v = []
    if cash_after_pct is not None and cash_after_pct < CASH_MIN_PCT - 1e-6:
        v.append({"code": "cash_floor", "message": f"买入后现金占比 {cash_after_pct:.1f}% 低于下限 {CASH_MIN_PCT:.0f}%"})
    meta = POOL_META.get(pool)
    if not meta:
        return v
    if post_weight_pct > meta["max_single_pct"] + 1e-6:
        v.append({"code": "max_single", "message": f"{meta['label']} 单票占比 {post_weight_pct:.1f}% 超上限 {meta['max_single_pct']:.0f}%"})
    if post_count > meta["max_positions"]:
        v.append({"code": "max_positions", "message": f"{meta['label']} 持仓 {post_count} 只超上限 {meta['max_positions']} 只"})
    if is_add and not meta["allow_add"]:
        v.append({"code": "add_one_shot", "message": f"{meta['label']} 禁止加仓"})
    return v


def assess_risk_guard(holdings: list[dict], sample_bars: list[dict] | None = None, settings: dict | None = None) -> dict:
    s = settings or {}
    closes = [float(b["close"]) for b in (sample_bars or []) if _f(b.get("close"))]
    rel_pos = {"available": False}
    vol_target = {"available": False}
    dd_guard = {"available": False}
    if len(closes) >= 20:
        win = closes[-250:]
        lo, hi, last = min(win), max(win), closes[-1]
        pos = (last - lo) / (hi - lo) if hi > lo else 0.5
        ma_win = closes[-min(len(closes), 200):]
        ma200 = sum(ma_win) / len(ma_win)
        rel_pos = {
            "available": True, "range_position": round(pos, 3), "ma200": round(ma200, 2),
            "ma_deviation_pct": round((last / ma200 - 1.0) * 100.0, 2),
            "label": "区间低位" if pos <= 0.25 else "区间高位" if pos >= 0.75 else "区间中部",
        }
        rets = [closes[i] / closes[i - 1] - 1.0 for i in range(max(1, len(closes) - 20), len(closes)) if closes[i - 1] > 0]
        if len(rets) >= 2:
            mu = sum(rets) / len(rets)
            vol = math.sqrt(sum((r - mu) ** 2 for r in rets) / len(rets)) * math.sqrt(252)
            if vol > 0:
                vol_target = {
                    "available": True, "realized_vol_annual": round(vol, 4),
                    "target_vol_annual": VOL_TARGET_ANNUAL,
                    "suggested_position_pct": round(max(0.0, min(100.0, VOL_TARGET_ANNUAL / vol * 100.0)), 1),
                }
        peak = max(closes)
        dd = (peak - last) / peak * 100.0 if peak > 0 else 0.0
        dd_guard = {
            "available": True, "drawdown_from_peak_pct": round(dd, 2),
            "limit_pct": MAX_DD_LIMIT_PCT, "breached": dd >= MAX_DD_LIMIT_PCT,
            "action": "已超回撤护栏，暂停新开仓" if dd >= MAX_DD_LIMIT_PCT else "回撤在安全范围内",
        }

    total_mv = sum((_f(h.get("shares"), 0) or 0) * (_f(h.get("price")) or _f(h.get("cost")) or 0) for h in holdings)
    breaches = []
    by_ind: dict[str, float] = {}
    top = None
    if total_mv > 0:
        for h in holdings:
            mv = (_f(h.get("shares"), 0) or 0) * (_f(h.get("price")) or _f(h.get("cost")) or 0)
            if mv <= 0:
                continue
            w = mv / total_mv * 100.0
            if top is None or w > top["weight_pct"]:
                top = {"symbol": h["symbol"], "name": h.get("name") or h["symbol"], "weight_pct": round(w, 1)}
            if w > MAX_SINGLE_WEIGHT_PCT:
                breaches.append(f"{h.get('name') or h['symbol']} 单票 {w:.1f}% 超 {MAX_SINGLE_WEIGHT_PCT:.0f}%")
            ind = str(h.get("industry") or "未分类")
            by_ind[ind] = by_ind.get(ind, 0.0) + w
        for ind, w in by_ind.items():
            if ind != "未分类" and w > MAX_INDUSTRY_WEIGHT_PCT:
                breaches.append(f"{ind} 合计 {w:.1f}% 超 {MAX_INDUSTRY_WEIGHT_PCT:.0f}%")
    return {
        "relative_position": rel_pos, "vol_target": vol_target, "drawdown_guard": dd_guard,
        "concentration": {"ok": not breaches, "top_position": top, "breaches": breaches,
                          "industry_weights": {k: round(v, 1) for k, v in by_ind.items()}},
        "switches": {
            "vol_target_enabled": bool(s.get("vol_target_enabled", False)),
            "drawdown_guard_enabled": bool(s.get("drawdown_guard_enabled", False)),
        },
    }


def compute_sell_targets(symbol: str, bars: list[dict], *, cost: float = 0.0, shares: int = 0,
                         style: str = "mid_long", chip: dict | None = None,
                         industry_val: dict | None = None, adjustments: dict | None = None) -> dict:
    """Compute multi-factor T1/T2/T3 target ladder and stop-loss with strict bounded adjustments."""
    closes = [float(b["close"]) for b in bars if _f(b.get("close"))]
    if len(closes) < 20:
        return {"ok": False, "error": "K线不足 20 根，无法测算卖出目标阶梯"}
    close = closes[-1]
    atr = _f(bars[-1].get("ATR14")) or max(close * 0.025, 0.01)
    style_key = style if style in ("long", "mid_long", "swing") else "mid_long"
    stop_mult = {"long": 2.5, "mid_long": 2.0, "swing": 1.5}[style_key]
    band = {"long": 0.25, "mid_long": 0.18, "swing": 0.12}[style_key]

    # Bounded adjustment check: NEVER permit loosening stop-loss.
    adj_info = {"applied": False, "rejected": []}
    val_bias = theme_bias = stop_tighten = 0.0
    if adjustments:
        reason = str(adjustments.get("reason") or "").strip()
        basis = str(adjustments.get("basis") or "").strip()
        if len(reason) < 8 or len(basis) < 8:
            adj_info["rejected"].append("调价必须同时提供至少 8 字的 reason 和 basis")
        else:
            vb = _f(adjustments.get("valuation_bias"), 0.0)
            tb = _f(adjustments.get("theme_bias"), 0.0)
            st = _f(adjustments.get("stop_tighten"), 0.0)
            if not (-0.10 <= vb <= 0.10):
                adj_info["rejected"].append("valuation_bias 越界 [-0.10, 0.10]")
            if not (-0.08 <= tb <= 0.08):
                adj_info["rejected"].append("theme_bias 越界 [-0.08, 0.08]")
            if not (0.0 <= st <= 0.30):
                adj_info["rejected"].append("stop_tighten 越界 [0, 0.30]（禁止放松止损）")
            if not adj_info["rejected"]:
                val_bias, theme_bias, stop_tighten = vb, tb, st
                adj_info.update({"applied": True, "reason": reason, "basis": basis})

    high_60 = max(float(b["high"]) for b in bars[-60:])
    high_120 = max(float(b["high"]) for b in bars[-min(len(bars), 120):])
    val_high = close * (1.0 + band + val_bias)
    if industry_val and industry_val.get("ok") and industry_val.get("pe_median") and industry_val.get("pe_ttm"):
        pe_s, pe_m = float(industry_val["pe_ttm"]), float(industry_val["pe_median"])
        if pe_s > 0 and pe_m > 0:
            ratio = max(0.75, min(1.35, pe_m / pe_s))
            val_high = close * ratio * (1.0 + val_bias)

    t1 = round(max(close + 1.2 * atr, min(high_60, close * 1.12)) * (1.0 + theme_bias * 0.5), 2)
    t2 = round(max(t1 + 1.2 * atr, max(high_120, val_high)), 2)
    t3 = round(max(t2 + 1.8 * atr, val_high * (1.08 + max(0.0, theme_bias))), 2)
    stop_dist = stop_mult * atr * (1.0 - stop_tighten)
    stop_px = round(max(0.01, close - stop_dist), 2)

    trims = [30, 40, 30]
    targets = []
    for idx, (lvl, name, px, pct, basis) in enumerate((
        ("T1", "第一目标", t1, trims[0], "60日压力区 / 波动率递推"),
        ("T2", "主目标", t2, trims[1], "估值中枢上沿 / 120日前高"),
        ("T3", "延伸目标", t3, trims[2], "趋势延续及情绪溢价上沿"),
    )):
        trim_sh = (int((shares * pct / 100.0) // LOT_SIZE) * LOT_SIZE) if shares > 0 else 0
        targets.append({
            "level": lvl, "name": name, "price": px,
            "upside_pct": round((px / close - 1.0) * 100.0, 2),
            "trim_pct": pct, "trim_shares": trim_sh, "basis": basis,
        })

    return {
        "ok": True, "symbol": symbol, "style": style_key, "current_price": round(close, 2),
        "cost": round(cost, 2) if cost else None, "shares": shares,
        "stop_loss": {"price": stop_px, "distance_pct": round((stop_px / close - 1.0) * 100.0, 2)},
        "targets": targets, "adjustments": adj_info,
        "chip_summary": {k: chip.get(k) for k in ("profit_ratio", "trapped_ratio", "average_cost", "concentration_90")} if chip and chip.get("ok") else None,
        "industry_valuation": {k: industry_val.get(k) for k in ("industry", "pe_ttm", "pe_median", "pe_percentile", "pb", "pb_median", "pb_percentile")} if industry_val and industry_val.get("ok") else None,
    }


def evaluate_time_stop(symbol: str, shares: int, cost: float, bars: list[dict],
                       trades: list[dict], *, phase: str = "unknown", override: dict | None = None) -> dict:
    if shares <= 0 or not bars or len(bars) < 10:
        return {"ok": True, "triggered": False, "available": False, "reason": "无持仓或K线不足"}
    lots: deque = deque()
    for t in sorted([r for r in trades if r.get("symbol") == symbol and r.get("side") in ("buy", "sell")],
                    key=lambda r: (str(r.get("trade_date") or ""), str(r.get("id") or ""))):
        q = int(t.get("shares") or 0)
        if q <= 0:
            continue
        if t["side"] == "buy":
            lots.append([q, str(t.get("trade_date") or "")[:10]])
        else:
            rem = q
            while rem > 0 and lots:
                take = min(rem, lots[0][0])
                lots[0][0] -= take
                rem -= take
                if lots[0][0] <= 0:
                    lots.popleft()
    if not lots:
        return {"ok": True, "triggered": False, "available": False, "reason": "流水未覆盖当前持仓"}
    entry_d = date.fromisoformat(lots[0][1])
    last_d = date.fromisoformat(str(bars[-1]["date"])[:10])
    holding_days = max(0, (last_d - entry_d).days)
    close = float(bars[-1]["close"])
    pnl_pct = ((close - cost) / cost * 100.0) if cost > 0 else 0.0
    threshold_days = max(7, int(round(20 * _PHASE_TIME_STOP_SCALE.get(phase, 1.0))))
    since_entry = [b for b in bars if str(b["date"])[:10] >= entry_d.isoformat()] or bars[-10:]
    peak_px = max(float(b["high"]) for b in since_entry)
    recent_hi = max(float(b["high"]) for b in since_entry[-10:])
    no_new_high = recent_hi < peak_px * 0.995
    triggered = pnl_pct < 0 and holding_days >= threshold_days and no_new_high
    return {
        "ok": True, "available": True, "symbol": symbol, "entry_date": entry_d.isoformat(),
        "holding_days": holding_days, "threshold_days": threshold_days, "phase": phase,
        "pnl_pct": round(pnl_pct, 2), "drawdown_from_peak_pct": round((peak_px - close) / peak_px * 100.0, 2) if peak_px > 0 else 0.0,
        "triggered": triggered, "overridden": bool(triggered and override),
        "override": override, "signal": "time_stop" if (triggered and not override) else "",
    }


# ---------------------------------------------------------------------------
# StockDesk Store + Background Monitor Daemon
# ---------------------------------------------------------------------------

class StockDesk:
    def __init__(self, workspace_dir: Path):
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.workspace_dir / "stock-desk.sqlite3"
        self.strategies = StockStrategyStore(self.workspace_dir)
        self._lock = Lock()
        self._last_sent: dict[str, float] = {}
        self._stop_event = Event()
        self._daemon: Thread | None = None
        self._init_db()

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=5)

    def _init_db(self) -> None:
        with closing(self._db()) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS desk_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS stock_holdings (
                    symbol TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
                    pool TEXT NOT NULL DEFAULT '', industry TEXT NOT NULL DEFAULT '',
                    shares INTEGER NOT NULL DEFAULT 0, cost REAL NOT NULL DEFAULT 0,
                    note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS stock_trades (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, trade_date TEXT NOT NULL,
                    symbol TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', side TEXT NOT NULL,
                    shares INTEGER NOT NULL, price REAL, amount REAL, fee REAL NOT NULL DEFAULT 0,
                    realized_pnl REAL, shares_before INTEGER, cost_before REAL,
                    shares_after INTEGER, cost_after REAL, cash_before REAL, cash_after REAL,
                    note TEXT NOT NULL DEFAULT '', rule_override TEXT
                );
                CREATE TABLE IF NOT EXISTS time_stop_overrides (
                    symbol TEXT PRIMARY KEY, reason TEXT NOT NULL, basis TEXT NOT NULL,
                    created_on TEXT NOT NULL, expires_on TEXT NOT NULL, days INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alert_rules (
                    id TEXT PRIMARY KEY, symbol TEXT NOT NULL, condition TEXT NOT NULL,
                    threshold REAL NOT NULL, note TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alert_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                    symbol TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
                    detail TEXT NOT NULL, pushed INTEGER NOT NULL DEFAULT 0, push_error TEXT DEFAULT ''
                );
            """)

    # --- Settings ---
    def get_settings(self) -> dict:
        defaults = {
            "total_capital": 100000.0, "available_cash": None,
            "vol_target_enabled": False, "drawdown_guard_enabled": False,
            "quiet_hours_enabled": False, "quiet_hours_start": "23:00", "quiet_hours_end": "07:00",
            "monitor_enabled": False, "monitor_strategy_id": "",
            "notify_channel": "dingtalk", "webhook_url": "", "webhook_secret": "",
            "cooldown_seconds": 1800,
        }
        with closing(self._db()) as conn:
            for k, v in conn.execute("SELECT key, value FROM desk_settings"):
                try:
                    defaults[k] = json.loads(v)
                except ValueError:
                    defaults[k] = v
        return defaults

    def save_settings(self, patch: dict) -> dict:
        cur = self.get_settings()
        allowed = set(cur.keys())
        with closing(self._db()) as conn, conn:
            for k, v in patch.items():
                if k in allowed:
                    conn.execute("INSERT OR REPLACE INTO desk_settings VALUES (?,?)",
                                 (k, json.dumps(v, ensure_ascii=False)))
        return self.get_settings()

    # --- Holdings ---
    def list_holdings(self) -> list[dict]:
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT symbol, name, pool, industry, shares, cost, note, updated_at FROM stock_holdings ORDER BY shares DESC, symbol"
            ).fetchall()
        return [
            {"symbol": r[0], "name": r[1], "pool": r[2], "industry": r[3],
             "shares": r[4], "cost": r[5], "note": r[6], "updated_at": r[7]}
            for r in rows
        ]

    def upsert_holding(self, payload: dict) -> dict:
        sym = _norm_symbol(payload.get("symbol") or "")
        pool = str(payload.get("pool") or "").strip()
        if pool and pool not in POOL_META:
            return {"ok": False, "error": "池类型无效"}
        existing = next((h for h in self.list_holdings() if h["symbol"] == sym), None)
        name = str(payload.get("name") or (existing["name"] if existing else sym)).strip()[:40]
        ind = str(payload.get("industry") or (existing["industry"] if existing else "")).strip()[:40]
        shares = max(0, int(_f(payload.get("shares"), existing["shares"] if existing else 0) or 0))
        cost = max(0.0, float(_f(payload.get("cost"), existing["cost"] if existing else 0.0) or 0.0))
        note = str(payload.get("note") or (existing["note"] if existing else "")).strip()[:200]
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO stock_holdings VALUES (?,?,?,?,?,?,?,?)",
                         (sym, name, pool, ind, shares, round(cost, 4), note, _now_str()))
        return {"ok": True, "holdings": self.list_holdings()}

    # --- Trade Ledger ---
    def apply_trade(self, payload: dict) -> dict:
        side = _norm_side(payload.get("side") or "")
        if not side:
            return {"ok": False, "error": "方向只能是 buy（买入）或 sell（卖出）"}
        try:
            sym = _norm_symbol(payload.get("symbol") or "")
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        shares = int(round(_f(payload.get("shares"), 0) or 0))
        if shares <= 0:
            return {"ok": False, "error": "股数必须大于 0"}
        if side == "buy" and shares % LOT_SIZE != 0:
            return {"ok": False, "error": f"买入必须是 {LOT_SIZE} 股整数倍"}
        price = _f(payload.get("price"))
        if not price or price <= 0:
            return {"ok": False, "error": "请提供有效的成交价"}
        force = bool(payload.get("force", False))
        explicit_fee = _f(payload.get("fee"))
        note = str(payload.get("note") or "").strip()[:200]
        t_date = str(payload.get("trade_date") or date.today().isoformat()).strip()[:10]

        with self._lock:
            holdings = self.list_holdings()
            cur = next((h for h in holdings if h["symbol"] == sym), None)
            held_sh = cur["shares"] if cur else 0
            held_cost = cur["cost"] if cur else 0.0
            pool = str(payload.get("pool") or (cur["pool"] if cur else "")).strip()
            name = str(payload.get("name") or (cur["name"] if cur else sym)).strip()[:40]

            if side == "sell" and shares > held_sh:
                return {"ok": False, "error": f"卖出 {shares} 股超过当前持仓 {held_sh} 股"}

            # 5-minute duplicate guard
            now = datetime.now()
            with closing(self._db()) as conn:
                dups = conn.execute(
                    "SELECT created_at, shares, price FROM stock_trades WHERE symbol=? AND side=? ORDER BY created_at DESC LIMIT 5",
                    (sym, side),
                ).fetchall()
            for c_at, d_sh, d_px in dups:
                if int(d_sh) == shares and abs(float(d_px or 0) - price) < 1e-6:
                    try:
                        if (now - datetime.strptime(c_at, "%Y-%m-%d %H:%M:%S")).total_seconds() < 300:
                            return {"ok": False, "error": "5 分钟内疑似重复录入同一笔成交"}
                    except ValueError:
                        pass

            amt = round(shares * price, 2)
            fee_info = calc_ashare_fee(side, amt, explicit_fee)
            fee = fee_info["total"]

            if side == "buy":
                new_sh = held_sh + shares
                new_cost = (held_sh * held_cost + amt + fee) / new_sh
                realized = None
                cash_delta = -(amt + fee)
            else:
                new_sh = held_sh - shares
                new_cost = held_cost if new_sh > 0 else 0.0
                realized = round((price - held_cost) * shares - fee, 2) if held_cost > 0 else None
                cash_delta = amt - fee

            settings = self.get_settings()
            cash_before = _f(settings.get("available_cash"))
            cash_after = round(max(0.0, cash_before + cash_delta), 2) if cash_before is not None else None

            override = None
            if side == "buy" and pool in POOL_META:
                total_cap = max(float(_f(settings.get("total_capital"), 100000.0)), amt)
                post_weight = (new_sh * price) / total_cap * 100.0
                post_count = sum(1 for h in holdings if h["pool"] == pool and h["shares"] > 0) + (0 if held_sh > 0 else 1)
                cash_pct = (cash_after / total_cap * 100.0) if cash_after is not None else None
                violations = _pool_gate_check(pool, post_weight, post_count, held_sh > 0, cash_pct)
                if violations and not force:
                    return {"ok": False, "gate": "pool_rules", "violations": violations,
                            "error": "违反四池风控规则：" + "；".join(x["message"] for x in violations)}
                if violations and force:
                    override = {"pool": pool, "violations": violations}

            rec_id = f"T{now.strftime('%Y%m%d%H%M%S')}{shares % 97:02d}{int(now.microsecond / 1000) % 10}"
            with closing(self._db()) as conn, conn:
                conn.execute("INSERT OR REPLACE INTO stock_holdings VALUES (?,?,?,?,?,?,?,?)",
                             (sym, name, pool, cur["industry"] if cur else "", new_sh, round(new_cost, 4),
                              cur["note"] if cur else "", _now_str()))
                if cash_after is not None:
                    conn.execute("INSERT OR REPLACE INTO desk_settings VALUES ('available_cash', ?)", (json.dumps(cash_after),))
                conn.execute(
                    "INSERT INTO stock_trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rec_id, now.strftime("%Y-%m-%d %H:%M:%S"), t_date, sym, name, side, shares,
                     round(price, 3), amt, fee, realized, held_sh, round(held_cost, 4),
                     new_sh, round(new_cost, 4), cash_before, cash_after, note,
                     json.dumps(override, ensure_ascii=False) if override else None),
                )
        return {"ok": True, "id": rec_id, "fee_detail": fee_info, "realized_pnl": realized, "rule_override": override}

    def sync_position(self, payload: dict) -> dict:
        sym = _norm_symbol(payload.get("symbol") or "")
        shares = max(0, int(_f(payload.get("shares"), 0) or 0))
        cost = max(0.0, float(_f(payload.get("cost"), 0.0) or 0.0))
        note = str(payload.get("note") or "持仓校正").strip()[:200]
        cur = next((h for h in self.list_holdings() if h["symbol"] == sym), None)
        rec_id = f"S{datetime.now().strftime('%Y%m%d%H%M%S%f')[:18]}"
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO stock_holdings VALUES (?,?,?,?,?,?,?,?)",
                         (sym, cur["name"] if cur else sym, cur["pool"] if cur else "",
                          cur["industry"] if cur else "", shares, round(cost, 4), cur["note"] if cur else "", _now_str()))
            conn.execute(
                "INSERT INTO stock_trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rec_id, _now_str(), date.today().isoformat(), sym, cur["name"] if cur else sym,
                 "adjust", shares, None, None, 0.0, None,
                 cur["shares"] if cur else 0, cur["cost"] if cur else 0.0,
                 shares, round(cost, 4), None, None, note, None),
            )
        return {"ok": True, "id": rec_id}

    def list_trades(self, limit: int = 100) -> list[dict]:
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT id, created_at, trade_date, symbol, name, side, shares, price, amount, fee, realized_pnl, "
                "shares_before, cost_before, shares_after, cost_after, note, rule_override "
                "FROM stock_trades ORDER BY created_at DESC LIMIT ?", (max(1, min(int(limit), 500)),),
            ).fetchall()
        return [
            {"id": r[0], "created_at": r[1], "trade_date": r[2], "symbol": r[3], "name": r[4],
             "side": r[5], "shares": r[6], "price": r[7], "amount": r[8], "fee": r[9], "realized_pnl": r[10],
             "shares_before": r[11], "cost_before": r[12], "shares_after": r[13], "cost_after": r[14],
             "note": r[15], "rule_override": json.loads(r[16]) if r[16] else None}
            for r in rows
        ]

    def trade_stats_and_diagnosis(self) -> dict:
        trades = self.list_trades(500)
        sells = [t for t in trades if t["side"] == "sell" and t["realized_pnl"] is not None]
        wins = [t["realized_pnl"] for t in sells if t["realized_pnl"] > 0]
        losses = [t["realized_pnl"] for t in sells if t["realized_pnl"] < 0]
        buys = [t for t in trades if t["side"] == "buy"]
        overrides = [t for t in buys if t["rule_override"]]
        avg_win = sum(wins) / len(wins) if wins else 0.0
        avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0
        return {
            "total_records": len(trades), "buy_count": len(buys), "sell_count": len(sells),
            "realized_pnl": round(sum(t["realized_pnl"] for t in sells), 2) if sells else 0.0,
            "total_fee": round(sum(t["fee"] or 0.0 for t in trades), 2),
            "win_rate_pct": round(len(wins) / len(sells) * 100.0, 1) if sells else None,
            "profit_loss_ratio": round(avg_win / avg_loss, 2) if avg_loss > 0 else None,
            "override_count": len(overrides),
            "compliance_pct": round((len(buys) - len(overrides)) / len(buys) * 100.0, 1) if buys else None,
        }

    # --- Time-Stop Overrides ---
    def record_override(self, symbol: str, reason: str, basis: str, days: int = 20) -> dict:
        sym = _norm_symbol(symbol)
        if not reason.strip() or not basis.strip():
            return {"ok": False, "error": "豁免必须填写原因与依据"}
        days = max(1, min(int(days or 20), MAX_OVERRIDE_DAYS))
        today = date.today()
        exp = today + timedelta(days=days)
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO time_stop_overrides VALUES (?,?,?,?,?,?)",
                         (sym, reason.strip()[:300], basis.strip()[:300], today.isoformat(), exp.isoformat(), days))
        return {"ok": True, "symbol": sym, "expires_on": exp.isoformat()}

    def clear_override(self, symbol: str) -> dict:
        sym = _norm_symbol(symbol)
        with closing(self._db()) as conn, conn:
            conn.execute("DELETE FROM time_stop_overrides WHERE symbol=?", (sym,))
        return {"ok": True}

    def list_overrides(self) -> list[dict]:
        today = date.today().isoformat()
        with closing(self._db()) as conn:
            rows = conn.execute("SELECT symbol, reason, basis, created_on, expires_on, days FROM time_stop_overrides").fetchall()
        return [
            {"symbol": r[0], "reason": r[1], "basis": r[2], "created_on": r[3],
             "expires_on": r[4], "days": r[5], "expired": r[4] < today}
            for r in rows
        ]

    # --- Alert Rules & History ---
    def list_alert_rules(self) -> list[dict]:
        with closing(self._db()) as conn:
            rows = conn.execute("SELECT id, symbol, condition, threshold, note, enabled, created_at FROM alert_rules ORDER BY created_at DESC").fetchall()
        return [{"id": r[0], "symbol": r[1], "condition": r[2], "threshold": r[3], "note": r[4], "enabled": bool(r[5]), "created_at": r[6]} for r in rows]

    def save_alert_rule(self, payload: dict) -> dict:
        sym = _norm_symbol(payload.get("symbol") or "")
        cond = str(payload.get("condition") or "").strip()
        if cond not in ("price_above", "price_below", "pct_change_up", "pct_change_down"):
            return {"ok": False, "error": "预警条件不支持"}
        thr = _f(payload.get("threshold"))
        if thr is None or (cond.startswith("price_") and thr <= 0):
            return {"ok": False, "error": "阈值无效"}
        rid = str(payload.get("id") or f"R{int(time.time() * 1000) % 10_000_000}")
        note = str(payload.get("note") or "").strip()[:160]
        enabled = 1 if payload.get("enabled", True) else 0
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO alert_rules VALUES (?,?,?,?,?,?,?)",
                         (rid, sym, cond, round(thr, 4), note, enabled, _now_str()))
        return {"ok": True, "id": rid, "rules": self.list_alert_rules()}

    def delete_alert_rule(self, rid: str) -> dict:
        with closing(self._db()) as conn, conn:
            conn.execute("DELETE FROM alert_rules WHERE id=?", (str(rid or ""),))
        return {"ok": True, "rules": self.list_alert_rules()}

    def list_alert_history(self, limit: int = 40) -> list[dict]:
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT id, created_at, symbol, kind, title, detail, pushed, push_error "
                "FROM alert_history ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 200)),),
            ).fetchall()
        return [{"id": r[0], "created_at": r[1], "symbol": r[2], "kind": r[3],
                 "title": r[4], "detail": r[5], "pushed": bool(r[6]), "push_error": r[7]} for r in rows]

    # --- Monitor Scan & Backups ---
    def scan_once(self, *, respect_trading_hours: bool = False) -> dict:
        if respect_trading_hours and not is_ashare_trading_now():
            return {"ok": True, "skipped": "non_trading_hours", "triggered": 0}
        settings = self.get_settings()
        rules = [r for r in self.list_alert_rules() if r["enabled"]]
        holdings = self.list_holdings()
        overrides = {o["symbol"]: o for o in self.list_overrides() if not o["expired"]}
        trades = self.list_trades(500)
        strat_id = settings.get("monitor_strategy_id") or ""
        strat = next((s for s in self.strategies.list() if s["id"] == strat_id), None) if strat_id else None
        sent = fetch_market_sentiment(self.workspace_dir)
        phase = sent.get("phase") or "unknown"
        quiet = in_quiet_hours(settings)
        cooldown = float(settings.get("cooldown_seconds") or 1800)
        symbols = sorted({h["symbol"] for h in holdings} | {r["symbol"] for r in rules})
        alerts_fired = []
        now_t = time.time()

        for sym in symbols:
            kres = fetch_klines(sym, "1d", 120)
            bars = kres.get("bars") or [] if kres.get("ok") else []
            if not bars:
                continue
            price = float(bars[-1]["close"])
            pct = _f(bars[-1].get("pctChg"), 0.0)
            for r in [x for x in rules if x["symbol"] == sym]:
                cond, thr = r["condition"], float(r["threshold"])
                hit = (cond == "price_above" and price >= thr) or (cond == "price_below" and price <= thr) or \
                      (cond == "pct_change_up" and pct >= abs(thr)) or (cond == "pct_change_down" and pct <= -abs(thr))
                if hit:
                    alerts_fired.append((sym, cond, f"{sym} 触发 {cond}", f"现价 {price:.2f}（涨跌 {pct:+.2f}%），阈值 {thr} {r['note']}"))
            h = next((x for x in holdings if x["symbol"] == sym and x["shares"] > 0), None)
            if h:
                ts = evaluate_time_stop(sym, h["shares"], h["cost"], bars, trades, phase=phase, override=overrides.get(sym))
                if ts.get("triggered") and not ts.get("overridden"):
                    alerts_fired.append((sym, "time_stop", f"{sym} 时间止损提醒",
                                         f"持有 {ts['holding_days']} 天（阈值 {ts['threshold_days']} 天），浮亏 {ts['pnl_pct']:.1f}%"))
                if strat:
                    if eval_signal_expr(strat["exit_expr"], bars, len(bars) - 1):
                        alerts_fired.append((sym, "strategy_exit", f"{sym} 策略卖出信号", f"策略 {strat['name']} 触发出场条件"))
            elif strat and eval_signal_expr(strat["entry_expr"], bars, len(bars) - 1):
                alerts_fired.append((sym, "strategy_entry", f"{sym} 策略买入信号", f"策略 {strat['name']} 触发入场条件"))

        saved = 0
        for sym, kind, title, detail in alerts_fired:
            dkey = f"{sym}:{kind}"
            if (now_t - self._last_sent.get(dkey, 0.0)) < cooldown:
                continue
            self._last_sent[dkey] = now_t
            pushed = 0
            push_err = ""
            if settings.get("webhook_url") and not quiet:
                res = send_webhook(settings.get("notify_channel", "dingtalk"),
                                   settings["webhook_url"], title, f"**{title}**\n\n{detail}",
                                   secret=settings.get("webhook_secret", ""))
                pushed = 1 if res.get("ok") else 0
                push_err = "" if pushed else str(res.get("error") or "")[:160]
            with closing(self._db()) as conn, conn:
                conn.execute("INSERT INTO alert_history(created_at,symbol,kind,title,detail,pushed,push_error) VALUES (?,?,?,?,?,?,?)",
                             (_now_str(), sym, kind, title, detail, pushed, push_err))
            saved += 1
        return {"ok": True, "scanned": len(symbols), "triggered": len(alerts_fired), "recorded": saved, "quiet": quiet}

    def backup_dbs(self) -> dict:
        bdir = self.workspace_dir / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        created = []
        for src in sorted(self.workspace_dir.glob("*.sqlite3")):
            dst = bdir / f"{src.stem}_{stamp}.sqlite3"
            try:
                with closing(sqlite3.connect(src)) as s_conn, closing(sqlite3.connect(dst)) as d_conn:
                    s_conn.backup(d_conn)
                created.append(dst.name)
            except sqlite3.Error:
                continue
        all_files = sorted(bdir.glob("*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in all_files[20:]:
            old.unlink(missing_ok=True)
        return {"ok": True, "created": created, "backups": [f.name for f in all_files[:20]]}

    def list_backups(self) -> list[str]:
        bdir = self.workspace_dir / "backups"
        if not bdir.is_dir():
            return []
        return [f.name for f in sorted(bdir.glob("*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]]

    def overview(self) -> dict:
        settings = self.get_settings()
        holdings = self.list_holdings()
        cash = _f(settings.get("available_cash"))
        cap = float(_f(settings.get("total_capital"), 100000.0))
        alloc = compute_allocation(holdings, cap, available_cash=cash)
        risk = assess_risk_guard(holdings, settings=settings)
        return {
            "ok": True,
            "settings": {k: ("***" if k in ("webhook_secret",) and v else v) for k, v in settings.items()},
            "holdings": holdings,
            "allocation": alloc,
            "risk_guard": risk,
            "trades": self.list_trades(60),
            "stats": self.trade_stats_and_diagnosis(),
            "overrides": self.list_overrides(),
            "alert_rules": self.list_alert_rules(),
            "alert_history": self.list_alert_history(30),
            "strategies": self.strategies.list(),
            "backups": self.list_backups(),
            "monitor_running": bool(self._daemon and self._daemon.is_alive()),
        }

    def start_daemon(self) -> None:
        if self._daemon and self._daemon.is_alive():
            return
        self._stop_event.clear()
        def _loop():
            while not self._stop_event.is_set():
                try:
                    if self.get_settings().get("monitor_enabled"):
                        self.scan_once(respect_trading_hours=True)
                except Exception:
                    pass
                self._stop_event.wait(60.0)
        self._daemon = Thread(target=_loop, daemon=True, name="beyondprice-stock-monitor")
        self._daemon.start()

    def stop_daemon(self) -> None:
        self._stop_event.set()
