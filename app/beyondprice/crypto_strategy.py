"""Pure-stdlib BTC quant strategies (11 strategies), dynamic exits, and 60/20/20 backtester.

Ported from monitor_stock_crypto app/crypto/strategy.py, exits.py, and research/backtest.py.
Zero third-party dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

# ---------------------------------------------------------------------------
# Indicators
# ---------------------------------------------------------------------------

def sma(values: list[float], n: int) -> float | None:
    if n <= 0 or len(values) < n:
        return None
    return sum(values[-n:]) / n


def ema_series(values: list[float], n: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (n + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def macd_series(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9):
    if len(closes) < slow:
        return [None] * len(closes), [None] * len(closes), [None] * len(closes)
    ef, es = ema_series(closes, fast), ema_series(closes, slow)
    dif = [a - b for a, b in zip(ef, es)]
    dea = ema_series(dif, signal)
    hist = [d - e for d, e in zip(dif, dea)]
    return dif, dea, hist


def rsi(closes: list[float], period: int = 14) -> float | None:
    if period <= 0 or len(closes) < period + 1:
        return None
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(-period, 0)]
    losses = [max(-(closes[i] - closes[i - 1]), 0.0) for i in range(-period, 0)]
    avg_g, avg_l = sum(gains) / period, sum(losses) / period
    if avg_l == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + avg_g / avg_l)


# ---------------------------------------------------------------------------
# 11 Pure-Function Strategies
# ---------------------------------------------------------------------------

def ma_cross_signal(closes: list[float], cur: int, fast: int = 12, slow: int = 26) -> int | None:
    f, s = sma(closes, fast), sma(closes, slow)
    if f is None or s is None:
        return None
    return 1 if f > s else -1


def rsi_revert_signal(closes: list[float], cur: int, period: int = 14,
                      oversold: float = 30.0, overbought: float = 70.0) -> int | None:
    r = rsi(closes, period)
    if r is None:
        return None
    if r <= oversold:
        return 1
    if r >= overbought:
        return -1
    return None


def bollinger_signal(closes: list[float], cur: int, period: int = 20, k: float = 2.0) -> int | None:
    if period <= 1 or len(closes) < period:
        return None
    win = closes[-period:]
    mid = sum(win) / period
    std = (sum((x - mid) ** 2 for x in win) / period) ** 0.5
    px = closes[-1]
    if px < mid - k * std:
        return 1
    if px > mid + k * std:
        return -1
    return None


def breakout_signal(closes: list[float], cur: int, n: int = 20) -> int | None:
    if n <= 0 or len(closes) < n + 1:
        return None
    win = closes[-n - 1:-1]
    px = closes[-1]
    if px > max(win):
        return 1
    if px < min(win):
        return -1
    return None


def macd_hist_signal(closes: list[float], cur: int, fast: int = 12, slow: int = 26, signal: int = 9) -> int | None:
    if fast <= 0 or slow <= 0 or signal <= 0 or len(closes) < fast + slow:
        return None
    _, _, hist = macd_series(closes, fast=fast, slow=slow, signal=signal)
    h = hist[-1]
    if h is None:
        return None
    return 1 if h > 0 else -1


def rsi2_revert_signal(closes: list[float], cur: int, oversold: float = 10.0, release: float = 65.0) -> int | None:
    r = rsi(closes, 2)
    if r is None:
        return None
    if r <= oversold:
        return 1
    if r >= release:
        return -1
    return None


def roc_momentum_signal(closes: list[float], cur: int, n: int = 12, up: float = 0.003, down: float = 0.003) -> int | None:
    if n <= 0 or len(closes) < n + 1:
        return None
    base = closes[-n - 1]
    if not base:
        return None
    roc = closes[-1] / base - 1.0
    if roc >= up:
        return 1
    if roc <= -down:
        return -1
    return None


def dip_revert_signal(closes: list[float], cur: int, n: int = 20, k: float = 2.0,
                      period: int = 14, oversold: float = 30.0) -> int | None:
    need = max(n + 1, period + 2)
    if n <= 2 or len(closes) < need:
        return None
    prev, px = closes[-2], closes[-1]
    hist = closes[:-1]
    win = hist[-n:]
    mid = sum(win) / n
    std = (sum((x - mid) ** 2 for x in win) / n) ** 0.5
    r = rsi(hist, period)
    if r is None:
        return None
    if prev <= min(win) and r <= oversold and prev < mid - k * std and px > prev:
        return 1
    if px >= sum(closes[-n:]) / n:
        return 0
    return None


def rip_fade_signal(closes: list[float], cur: int, n: int = 20, k: float = 2.0,
                    period: int = 14, overbought: float = 70.0) -> int | None:
    need = max(n + 1, period + 2)
    if n <= 2 or len(closes) < need:
        return None
    prev, px = closes[-2], closes[-1]
    hist = closes[:-1]
    win = hist[-n:]
    mid = sum(win) / n
    std = (sum((x - mid) ** 2 for x in win) / n) ** 0.5
    r = rsi(hist, period)
    if r is None:
        return None
    if prev >= max(win) and r >= overbought and prev > mid + k * std and px < prev:
        return -1
    if px <= sum(closes[-n:]) / n:
        return 0
    return None


SPIKE_HOLD = 96
BURST_HOLD = 96


def bar_volume(bar: dict) -> float:
    return float(bar.get("volume", bar.get("vol")) or 0.0)


def spike_revert_series(bars: list[dict], n: int = 12, vol_k: float = 2.0) -> list[int | None]:
    m = len(bars)
    out: list[int | None] = [None] * m
    if n <= 0 or vol_k <= 0 or m < n + 2:
        return out
    hi = [float(b.get("high") or 0.0) for b in bars]
    lo = [float(b.get("low") or 0.0) for b in bars]
    cl = [float(b["close"]) for b in bars]
    vol = [bar_volume(b) for b in bars]
    last, last_i = 0, -SPIKE_HOLD
    for i in range(n + 1, m):
        base = sum(vol[i - n:i]) / n
        c = 0
        if base > 0 and vol[i] >= vol_k * base and hi[i] > 0 and lo[i] > 0:
            mid = sum(cl[i + 1 - n:i + 1]) / n
            if cl[i] > mid and hi[i] >= max(hi[i - n:i]):
                c = -1
            elif cl[i] < mid and lo[i] <= min(lo[i - n:i]):
                c = 1
        if c:
            last, last_i = c, i
            out[i] = c
            continue
        age = i - last_i
        if age > SPIKE_HOLD:
            continue
        mid = sum(cl[i + 1 - n:i + 1]) / n
        if age == SPIKE_HOLD or (last < 0 and cl[i] <= mid) or (last > 0 and cl[i] >= mid):
            out[i] = 0
    return out


def spike_revert_signal(bars: list[dict], cur: int, n: int = 12, vol_k: float = 2.0) -> int | None:
    return spike_revert_series(bars, n=n, vol_k=vol_k)[-1] if bars else None


def burst_fade_series(closes: list[float], k: int = 3, thr: float = 0.05, hold: int = 24) -> list[int | None]:
    m = len(closes)
    out: list[int | None] = [None] * m
    if k <= 0 or thr <= 0 or hold <= 0 or hold > BURST_HOLD or m < k + 1:
        return out
    last_dir, last_i = 0, -(hold + 1)
    for i in range(k, m):
        base = closes[i - k]
        if base <= 0:
            continue
        ups = all(closes[j] > closes[j - 1] for j in range(i - k + 1, i + 1))
        dns = all(closes[j] < closes[j - 1] for j in range(i - k + 1, i + 1))
        cum = closes[i] / base - 1.0
        if (ups and cum >= thr) or (dns and cum <= -thr):
            last_dir = -1 if ups else 1
            last_i = i
            out[i] = last_dir
            continue
        if i - last_i == hold:
            out[i] = 0
    return out


def burst_fade_signal(closes: list[float], cur: int, k: int = 3, thr: float = 0.05, hold: int = 24) -> int | None:
    return burst_fade_series(closes, k=k, thr=thr, hold=hold)[-1] if closes else None


REGISTRY: dict[str, dict[str, Any]] = {
    "ma_cross": {"fn": ma_cross_signal, "defaults": {"fast": 12, "slow": 26}, "desc": "双均线趋势跟随"},
    "rsi_revert": {"fn": rsi_revert_signal, "defaults": {"period": 14, "oversold": 30.0, "overbought": 70.0}, "desc": "RSI 超买超卖回归"},
    "bollinger": {"fn": bollinger_signal, "defaults": {"period": 20, "k": 2.0}, "desc": "布林带均值回归"},
    "breakout": {"fn": breakout_signal, "defaults": {"n": 20}, "desc": "唐奇安通道突破"},
    "macd_hist": {"fn": macd_hist_signal, "defaults": {"fast": 12, "slow": 26, "signal": 9}, "desc": "MACD 动量"},
    "rsi2_revert": {"fn": rsi2_revert_signal, "defaults": {"oversold": 10.0, "release": 65.0}, "desc": "RSI(2) 超短回归"},
    "roc_momentum": {"fn": roc_momentum_signal, "defaults": {"n": 12, "up": 0.003, "down": 0.003}, "desc": "动量追势"},
    "dip_revert": {"fn": dip_revert_signal, "defaults": {"n": 20, "k": 2.0, "period": 14, "oversold": 30.0}, "desc": "超跌反弹组合"},
    "rip_fade": {"fn": rip_fade_signal, "defaults": {"n": 20, "k": 2.0, "period": 14, "overbought": 70.0}, "desc": "超涨回落组合"},
    "spike_revert": {"fn": spike_revert_signal, "defaults": {"n": 12, "vol_k": 2.0}, "bars": True, "desc": "放量高潮反转"},
    "burst_fade": {"fn": burst_fade_signal, "defaults": {"k": 3, "thr": 0.05, "hold": 24}, "desc": "急波动逆势"},
}


def needs_bars(name: str) -> bool:
    return bool(REGISTRY.get(name, {}).get("bars"))


def registry_signal(name: str, closes: list[float], cur: int, params: dict | None = None, *, bars: list[dict] | None = None) -> int | None:
    entry = REGISTRY.get(name)
    if entry is None:
        return None
    merged = {**entry["defaults"], **(params or {})}
    if entry.get("bars"):
        if bars is None:
            raise ValueError(f"strategy {name} requires full bars")
        return entry["fn"](bars, cur, **merged)
    return entry["fn"](closes, cur, **merged)


def signal_series(name: str, bars: list[dict], params: dict | None = None) -> list[int | None]:
    entry = REGISTRY.get(name)
    if entry is None:
        return [None] * len(bars)
    merged = {**entry["defaults"], **(params or {})}
    if name == "spike_revert":
        return spike_revert_series(bars, **merged)
    closes = [float(b["close"]) for b in bars]
    if name == "burst_fade":
        return burst_fade_series(closes, **merged)
    out: list[int | None] = []
    for i in range(len(closes)):
        out.append(entry["fn"](closes[:i + 1], 0, **merged))
    return out


def target_direction(signal: int | None, cur: int, allow_short: bool = False,
                     long_ok: bool = True, short_ok: bool = True) -> int:
    if signal is None:
        return cur
    if signal == 0:
        return 0
    if signal > 0:
        return 1 if (cur > 0 or long_ok) else 0
    return -1 if (cur < 0 or (allow_short and short_ok)) else 0


def resolve_target_units(key: str, signal: int | None, current_units: float, units: float,
                         allow_short: bool = False, long_ok: bool = True, short_ok: bool = True) -> float:
    if key == "pause":
        return 0.0
    if signal is None:
        return current_units
    _, _, mode = key.partition(":")
    cur = 1 if current_units > 1e-9 else (-1 if current_units < -1e-9 else 0)
    can_short = allow_short and mode != "long"
    target = target_direction(signal, cur, can_short, long_ok, short_ok)
    if signal < 0 and cur < 0 and not can_short:
        target = 0
    return target * units


# ---------------------------------------------------------------------------
# Dynamic Exits & Trailing Stops
# ---------------------------------------------------------------------------

COST_PAD = 0.0014


@dataclass(frozen=True)
class TrailRule:
    be_r: float | None = 1.0
    act_r: float | None = 2.0
    k_r: float | None = 1.5
    k_atr: float | None = None
    pad: float = COST_PAD


def atr_series(bars: list[dict], n: int = 14) -> list[float | None]:
    out: list[float | None] = []
    trs = []
    prev_c = None
    atr = None
    for b in bars:
        h, l, c = float(b["high"]), float(b["low"]), float(b["close"])
        tr = h - l if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
        prev_c = c
        trs.append(tr)
        if atr is None:
            if len(trs) == n:
                atr = sum(trs) / n
            else:
                out.append(None)
                continue
        else:
            atr = (atr * (n - 1) + tr) / n
        out.append(atr)
    return out


def stop_pct_from_atr(atr: float | None, price: float, k: float, floor_pct: float = 0.5, cap_pct: float = 6.0) -> float | None:
    if not atr or atr <= 0 or not price or price <= 0 or not k or k <= 0:
        return None
    return min(cap_pct, max(floor_pct, k * atr / price * 100.0))


def update_stop(side: int, entry_px: float, r_px: float, best: float, stop: float, stop_is_init: bool,
                rule: TrailRule, bar_high: float, bar_low: float, atr_now: float | None = None):
    if not r_px or r_px <= 0:
        return best, stop, stop_is_init
    if side > 0:
        best = max(best, bar_high)
        gain = (best - entry_px) / r_px
        cand = float("-inf")
        if rule.be_r is not None and gain >= rule.be_r:
            cand = max(cand, entry_px * (1.0 + rule.pad))
        if rule.act_r is not None and rule.k_r is not None and gain >= rule.act_r:
            cand = max(cand, best - rule.k_r * r_px)
        if rule.k_atr is not None and atr_now and gain >= 1.0:
            cand = max(cand, best - rule.k_atr * atr_now)
        if cand > stop:
            return best, cand, False
    else:
        best = min(best, bar_low)
        gain = (entry_px - best) / r_px
        cand = float("inf")
        if rule.be_r is not None and gain >= rule.be_r:
            cand = min(cand, entry_px * (1.0 - rule.pad))
        if rule.act_r is not None and rule.k_r is not None and gain >= rule.act_r:
            cand = min(cand, best + rule.k_r * r_px)
        if rule.k_atr is not None and atr_now and gain >= 1.0:
            cand = min(cand, best + rule.k_atr * atr_now)
        if cand < stop:
            return best, cand, False
    return best, stop, stop_is_init


# ---------------------------------------------------------------------------
# Fee/Slippage-Adjusted Backtester + 60/20/20 Alpha/Beta Validation
# ---------------------------------------------------------------------------

def _eval_filter(flt: dict | None, side: int, fng: float | None, funding: float | None) -> bool:
    if not flt:
        return True
    f = flt.get("factor")
    val = fng if f == "fng" else funding if f == "funding" else None
    if val is None:
        return True
    if side > 0:
        op, thr = flt.get("op"), float(flt.get("value", 0.0))
    else:
        s_cfg = flt.get("short") or {}
        op, thr = s_cfg.get("op"), float(s_cfg.get("value", 0.0))
    if op == "lt":
        return val < thr
    if op == "gt":
        return val > thr
    return True


def _segment_metrics(eq: list[float], bench: list[float], trades: int, gross_sum: float, cost_sum: float, bars_per_year: float) -> dict:
    if len(eq) < 2 or eq[0] <= 0:
        return {"net_return": 0.0, "max_dd": 0.0, "trades": trades, "cost_share": 0.0, "alpha_ann": 0.0, "beta": 0.0, "sharpe": 0.0}
    net_ret = eq[-1] / eq[0] - 1.0
    peak, mdd = eq[0], 0.0
    for v in eq:
        peak = max(peak, v)
        if peak > 0:
            mdd = max(mdd, (peak - v) / peak)
    rs = [eq[i] / eq[i - 1] - 1.0 for i in range(1, len(eq)) if eq[i - 1] > 0]
    rb = [bench[i] / bench[i - 1] - 1.0 for i in range(1, len(bench)) if bench[i - 1] > 0]
    alpha_ann = beta = sharpe = 0.0
    if len(rs) >= 2:
        ms = sum(rs) / len(rs)
        std = math.sqrt(sum((x - ms) ** 2 for x in rs) / len(rs))
        sharpe = (ms / std * math.sqrt(bars_per_year)) if std > 1e-12 else 0.0
    if len(rs) >= 5 and len(rb) == len(rs):
        ms, mb = sum(rs) / len(rs), sum(rb) / len(rb)
        vb = sum((x - mb) ** 2 for x in rb)
        if vb > 1e-12:
            beta = sum((x - ms) * (y - mb) for x, y in zip(rs, rb)) / vb
            alpha_ann = (ms - beta * mb) * bars_per_year
    cost_share = (cost_sum / gross_sum) if gross_sum > 1e-9 else (1.0 if cost_sum > 0 else 0.0)
    return {
        "net_return": round(net_ret, 6), "max_dd": round(mdd, 6), "trades": trades,
        "cost_share": round(cost_share, 4), "alpha_ann": round(alpha_ann, 4),
        "beta": round(beta, 3), "sharpe": round(sharpe, 2),
    }


def run_crypto_backtest(
    bars: list[dict],
    key: str,
    params: dict | None = None,
    *,
    stops: tuple[float, float] | None = (2.0, 4.0),
    filter_cfg: dict | None = None,
    reverse: bool = False,
    fee_rate: float = 0.0005,
    slippage: float = 0.0002,
    bars_per_year: float = 8760.0,
    fng_latest: float | None = None,
    funding_latest: float | None = None,
) -> dict:
    """Run deterministic post-fee/slippage crypto backtest with 60/20/20 split & alpha/beta."""
    if not bars or len(bars) < 30:
        return {"ok": False, "error": f"K线不足（{len(bars or [])} 根），至少需要 30 根"}
    name, _, mode = str(key).partition(":")
    if name not in REGISTRY:
        return {"ok": False, "error": f"未知策略：{name}"}
    allow_short = mode == "both"
    sigs = signal_series(name, bars, params)
    sl_pct, tp_pct = stops if stops else (0.0, 0.0)
    side_cost = fee_rate + slippage

    eq = 1.0
    pos = 0
    entry_px = 0.0
    equity_curve = [1.0]
    bench_curve = [1.0]
    trades_log = []
    bar_trades = [0]
    bar_gross = [0.0]
    bar_cost = [0.0]
    c0 = float(bars[0]["close"])

    for i in range(1, len(bars)):
        b = bars[i]
        px = float(b["close"])
        prev_px = float(bars[i - 1]["close"])
        step_r = (px / prev_px - 1.0) if prev_px > 0 else 0.0
        t_cnt = 0
        g_acc = 0.0
        c_acc = 0.0

        # Mark-to-market return while holding
        if pos != 0:
            eq *= max(0.01, 1.0 + pos * step_r)

        # Check SL/TP intrabar on high/low
        stopped_side = 0
        if pos != 0 and entry_px > 0 and (sl_pct > 0 or tp_pct > 0):
            hi, lo = float(b["high"]), float(b["low"])
            sl_hit = (sl_pct > 0) and ((pos > 0 and lo <= entry_px * (1 - sl_pct / 100.0)) or (pos < 0 and hi >= entry_px * (1 + sl_pct / 100.0)))
            tp_hit = (tp_pct > 0) and ((pos > 0 and hi >= entry_px * (1 + tp_pct / 100.0)) or (pos < 0 and lo <= entry_px * (1 - tp_pct / 100.0)))
            if sl_hit:
                raw_ret = -sl_pct / 100.0
                eq *= max(0.01, 1.0 - side_cost)
                g_acc += abs(raw_ret)
                c_acc += 2.0 * side_cost
                t_cnt += 1
                trades_log.append({"ts": b.get("ts"), "side": "close_sl", "pos": pos, "price": round(px, 2), "pnl_pct": round((raw_ret - 2 * side_cost) * 100, 3)})
                stopped_side = pos
                pos = 0
                entry_px = 0.0
            elif tp_hit:
                raw_ret = tp_pct / 100.0
                eq *= max(0.01, 1.0 - side_cost)
                g_acc += abs(raw_ret)
                c_acc += 2.0 * side_cost
                t_cnt += 1
                trades_log.append({"ts": b.get("ts"), "side": "close_tp", "pos": pos, "price": round(px, 2), "pnl_pct": round((raw_ret - 2 * side_cost) * 100, 3)})
                pos = 0
                entry_px = 0.0

        # Apply signal
        sig = sigs[i]
        if stopped_side and reverse and allow_short:
            target = -stopped_side
        else:
            l_ok = _eval_filter(filter_cfg, 1, fng_latest, funding_latest)
            s_ok = _eval_filter(filter_cfg, -1, fng_latest, funding_latest)
            target = target_direction(sig, pos, allow_short, l_ok, s_ok)

        if target != pos:
            if pos != 0:
                pnl = pos * (px / entry_px - 1.0) if entry_px > 0 else 0.0
                eq *= max(0.01, 1.0 - side_cost)
                g_acc += abs(pnl)
                c_acc += side_cost
                t_cnt += 1
                trades_log.append({"ts": b.get("ts"), "side": "close", "pos": pos, "price": round(px, 2), "pnl_pct": round((pnl - 2 * side_cost) * 100, 3)})
            if target != 0:
                eq *= max(0.01, 1.0 - side_cost)
                c_acc += side_cost
                entry_px = px
                trades_log.append({"ts": b.get("ts"), "side": "long" if target > 0 else "short", "pos": target, "price": round(px, 2), "pnl_pct": None})
            else:
                entry_px = 0.0
            pos = target

        equity_curve.append(eq)
        bench_curve.append(px / c0 if c0 > 0 else 1.0)
        bar_trades.append(t_cnt)
        bar_gross.append(g_acc)
        bar_cost.append(c_acc)

    n = len(equity_curve)
    t_end = int(n * 0.6)
    v_end = int(n * 0.8)
    splits = {
        "train": _segment_metrics(equity_curve[:t_end], bench_curve[:t_end], sum(bar_trades[:t_end]), sum(bar_gross[:t_end]), sum(bar_cost[:t_end]), bars_per_year),
        "valid": _segment_metrics(equity_curve[t_end:v_end], bench_curve[t_end:v_end], sum(bar_trades[t_end:v_end]), sum(bar_gross[t_end:v_end]), sum(bar_cost[t_end:v_end]), bars_per_year),
        "holdout": _segment_metrics(equity_curve[v_end:], bench_curve[v_end:], sum(bar_trades[v_end:]), sum(bar_gross[v_end:]), sum(bar_cost[v_end:]), bars_per_year),
        "full": _segment_metrics(equity_curve, bench_curve, sum(bar_trades), sum(bar_gross), sum(bar_cost), bars_per_year),
    }
    return {
        "ok": True, "key": key, "params": params or {}, "stops": list(stops) if stops else None,
        "bars": len(bars), "splits": splits,
        "equity": [{"ts": bars[i].get("ts"), "strategy": round(equity_curve[i], 6), "benchmark": round(bench_curve[i], 6)}
                   for i in range(0, n, max(1, n // 240))],
        "trades": trades_log[-100:],
    }
