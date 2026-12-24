"""Pure-stdlib A-share AST strategy engine, fee model, backtester, and XIRR.

Ported from monitor_stock app/core/expr.py and app/services/backtest_service.py:
- Zero eval()/exec(): strict AST whitelist interpreter (<=500 chars, <=120 nodes, <=250 lookback)
- Single source of truth for A-share fees (commission 0.025% min 5 CNY, sell stamp 0.05%, transfer 0.001%)
- T close signal -> T+1 open fill with slippage, board-aware limit-up/down fill block, 100-share lot
- Benchmark comparison (hs300/zz500/sh/sz) with excess return, annualized alpha, and beta
- SQLite strategy template library (stock_strategies)
"""
from __future__ import annotations

import ast
from contextlib import closing
from datetime import date, datetime
import math
from pathlib import Path
import re
import sqlite3
from typing import Any

from .stock_analytics import fetch_klines

# ---------------------------------------------------------------------------
# Single-source A-share fee model
# ---------------------------------------------------------------------------
COMMISSION_RATE = 0.00025
COMMISSION_MIN = 5.0
STAMP_RATE = 0.0005
TRANSFER_RATE = 0.00001
LOT_SIZE = 100
TRADING_DAYS_PER_YEAR = 252

BENCHMARKS = {
    "hs300": ("000300.SH", "沪深300"),
    "zz500": ("000905.SH", "中证500"),
    "sh": ("000001.SH", "上证指数"),
    "sz": ("399001.SZ", "深证成指"),
}


def calc_ashare_fee(side: str, amount: float, explicit_fee: float | None = None) -> dict:
    """Calculate A-share trade fee. Shared by both backtest and trade ledger."""
    amt = max(0.0, float(amount or 0.0))
    if explicit_fee is not None and explicit_fee >= 0:
        return {"commission": 0.0, "stamp_tax": 0.0, "transfer": 0.0, "total": round(float(explicit_fee), 2), "explicit": True}
    if amt <= 0:
        return {"commission": 0.0, "stamp_tax": 0.0, "transfer": 0.0, "total": 0.0, "explicit": False}
    commission = max(COMMISSION_MIN, amt * COMMISSION_RATE)
    stamp_tax = amt * STAMP_RATE if str(side).lower() in ("sell", "s", "卖出") else 0.0
    transfer = amt * TRANSFER_RATE
    return {
        "commission": round(commission, 2),
        "stamp_tax": round(stamp_tax, 2),
        "transfer": round(transfer, 2),
        "total": round(commission + stamp_tax + transfer, 2),
        "explicit": False,
    }


# ---------------------------------------------------------------------------
# Strict AST Expression Engine (No eval/exec)
# ---------------------------------------------------------------------------
MAX_EXPR_LEN = 500
MAX_AST_NODES = 120
MAX_LOOKBACK = 250
MAX_CALL_ARGS = 3
ALLOWED_FUNCS = frozenset({"REF", "MA", "CROSS", "LLV", "HHV", "ATR", "abs", "max", "min", "round"})

_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
}
_UNARYOPS = {
    ast.UAdd: lambda a: +a,
    ast.USub: lambda a: -a,
    ast.Not: lambda a: not a,
}
_CMPOPS = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
}
_ALLOWED_NODES = (
    ast.Expression, ast.Constant, ast.Name, ast.Load,
    ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.Call,
    ast.And, ast.Or, ast.Not, ast.UAdd, ast.USub,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)


class ExprError(ValueError):
    pass


def normalize_expr(expr: str) -> str:
    if not expr:
        return ""
    s = re.sub(r"\bCROSS\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)",
               r"CROSS('\1','\2')", str(expr))
    s = re.sub(r"\b(MA|REF|LLV|HHV)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*(,)",
               r"\1('\2'\3", s)
    return s.strip()


def _to_f(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _clip_lb(n: Any, default: int = 20) -> int:
    try:
        val = int(n)
    except (TypeError, ValueError):
        val = default
    return max(1, min(MAX_LOOKBACK, val))


def parse_expr(expr: str, *, normalized: bool = False) -> ast.Expression:
    text = expr if normalized else normalize_expr(expr or "")
    if len(text) > MAX_EXPR_LEN:
        raise ExprError(f"表达式过长（{len(text)} > {MAX_EXPR_LEN}）")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ExprError(f"语法错误：{exc.msg}") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        raise ExprError(f"表达式过于复杂（{len(nodes)} > {MAX_AST_NODES} 节点）")
    for node in nodes:
        if not isinstance(node, _ALLOWED_NODES):
            raise ExprError(f"不允许的语法节点：{type(node).__name__}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, bool, type(None))):
            raise ExprError("仅允许数值/字符串/布尔/空值常量")
        if isinstance(node, ast.Name) and (not isinstance(node.ctx, ast.Load) or node.id.startswith("_")):
            raise ExprError("不允许访问内部名称或赋值")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_FUNCS:
                raise ExprError("仅允许调用白名单函数")
            if node.keywords or len(node.args) > MAX_CALL_ARGS:
                raise ExprError("函数参数超限或含关键字参数")
    return tree


def check_expr(expr: str) -> tuple[bool, str]:
    if not (expr or "").strip():
        return True, ""
    try:
        parse_expr(expr)
        return True, ""
    except ExprError as exc:
        return False, str(exc)


def _build_env(series: list[dict], idx: int) -> dict[str, Any]:
    def REF(field: Any, n: Any = 1):
        if not isinstance(field, str):
            return field
        t = idx - _clip_lb(n, 1)
        return series[t].get(field) if 0 <= t < len(series) else None

    def MA(field: Any, n: Any = 5):
        if not isinstance(field, str):
            return None
        s = max(0, idx - _clip_lb(n, 5) + 1)
        vals = [x for i in range(s, idx + 1) if (x := _to_f(series[i].get(field))) is not None]
        return sum(vals) / len(vals) if vals else None

    def CROSS(fast: Any, slow: Any) -> bool:
        if idx <= 0 or not isinstance(fast, str) or not isinstance(slow, str):
            return False
        cf, cs = _to_f(series[idx].get(fast)), _to_f(series[idx].get(slow))
        pf, ps = _to_f(series[idx - 1].get(fast)), _to_f(series[idx - 1].get(slow))
        return None not in (cf, cs, pf, ps) and cf > cs and pf <= ps

    def LLV(field: Any, n: Any = 20):
        if not isinstance(field, str):
            return None
        s = max(0, idx - _clip_lb(n, 20) + 1)
        vals = [x for i in range(s, idx + 1) if (x := _to_f(series[i].get(field))) is not None]
        return min(vals) if vals else None

    def HHV(field: Any, n: Any = 20):
        if not isinstance(field, str):
            return None
        s = max(0, idx - _clip_lb(n, 20) + 1)
        vals = [x for i in range(s, idx + 1) if (x := _to_f(series[i].get(field))) is not None]
        return max(vals) if vals else None

    def ATR(n: Any = 14):
        lo_i = max(1, idx - _clip_lb(n, 14) + 1)
        trs = []
        for i in range(lo_i, idx + 1):
            hi, lo = _to_f(series[i].get("high")), _to_f(series[i].get("low"))
            if hi is None or lo is None:
                continue
            tr = hi - lo
            pc = _to_f(series[i - 1].get("close"))
            if pc is not None:
                tr = max(tr, abs(hi - pc), abs(lo - pc))
            trs.append(tr)
        return sum(trs) / len(trs) if trs else None

    env = dict(series[idx])
    env.update({"REF": REF, "MA": MA, "CROSS": CROSS, "LLV": LLV, "HHV": HHV, "ATR": ATR,
                "abs": abs, "max": max, "min": min, "round": round})
    return env


def eval_expr(tree: ast.Expression, env: dict[str, Any]) -> Any:
    def walk(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return env.get(node.id)
        if isinstance(node, ast.UnaryOp):
            return _UNARYOPS[type(node.op)](walk(node.operand))
        if isinstance(node, ast.BinOp):
            return _BINOPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                res: Any = True
                for item in node.values:
                    res = walk(item)
                    if not res:
                        return res
                return res
            res = False
            for item in node.values:
                res = walk(item)
                if res:
                    return res
            return res
        if isinstance(node, ast.Compare):
            left = walk(node.left)
            for op_node, comp in zip(node.ops, node.comparators):
                right = walk(comp)
                if left is None or right is None or not _CMPOPS[type(op_node)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Call):
            return env[node.func.id](*[walk(a) for a in node.args])
        raise ExprError("unsupported node")

    return walk(tree)


def eval_signal_expr(expr: str, series: list[dict], idx: int) -> bool:
    if not (expr or "").strip():
        return False
    try:
        tree = parse_expr(expr)
        return bool(eval_expr(tree, _build_env(series, idx)))
    except (ExprError, TypeError, ValueError, ZeroDivisionError, OverflowError, IndexError):
        return False


# ---------------------------------------------------------------------------
# Strategy Template Store
# ---------------------------------------------------------------------------

SEED_STRATEGIES = [
    ("ma_cross_5_20", "双均线金叉趋势", "5日线上穿20日线买入，跌破20日线卖出。", "CROSS(MA5, MA20)", "close < MA20"),
    ("macd_momentum", "MACD 零轴动量", "DIF 上穿 DEA 且收盘站上 MA20 买入，DIF 跌破 DEA 卖出。", "CROSS(DIF, DEA) and close > MA20", "CROSS(DEA, DIF)"),
    ("rsi_rebound", "RSI 超卖企稳反弹", "RSI6 低于 28 且收盘高于前日买入，RSI6 高于 72 止盈。", "RSI6 < 28 and close > REF(close, 1)", "RSI6 > 72"),
    ("breakout_20", "20日平台突破", "收盘突破前 20 日高点且均线多头买入，跌破 10 日均线离场。", "close > REF(HHV(high, 20), 1) and MA5 > MA10", "close < MA10"),
    ("ma_atr_trend", "均线多头波动率保护", "MA10 > MA20 且 RSI14 处于 45~70 温和区间买入，跌破 MA20 或回撤 2*ATR 离场。", "MA10 > MA20 and RSI14 > 45 and RSI14 < 70", "close < MA20 or close < HHV(close, 10) - 2 * ATR(14)"),
]


class StockStrategyStore:
    def __init__(self, workspace_dir: Path):
        self.db_path = Path(workspace_dir) / "stock-desk.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS stock_strategies (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '',
                entry_expr TEXT NOT NULL, exit_expr TEXT NOT NULL,
                is_preset INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
            )""")
            now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
            for sid, name, desc, entry, exit_ in SEED_STRATEGIES:
                conn.execute("INSERT OR IGNORE INTO stock_strategies VALUES (?,?,?,?,?,1,?)",
                             (sid, name, desc, entry, exit_, now))

    def _db(self):
        return sqlite3.connect(self.db_path, timeout=5)

    def list(self) -> list[dict]:
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT id, name, description, entry_expr, exit_expr, is_preset, updated_at "
                "FROM stock_strategies ORDER BY is_preset DESC, updated_at DESC"
            ).fetchall()
        return [
            {"id": r[0], "name": r[1], "description": r[2], "entry_expr": r[3],
             "exit_expr": r[4], "is_preset": bool(r[5]), "updated_at": r[6]}
            for r in rows
        ]

    def save(self, payload: dict) -> dict:
        name = str(payload.get("name") or "").strip()[:60]
        entry = str(payload.get("entry_expr") or "").strip()
        exit_ = str(payload.get("exit_expr") or "").strip()
        desc = str(payload.get("description") or "").strip()[:200]
        sid = str(payload.get("id") or "").strip() or re.sub(r"[^a-zA-Z0-9_-]", "", name.lower())[:24] or f"s_{int(datetime.utcnow().timestamp())}"
        if not name or not entry:
            return {"ok": False, "error": "策略名称和入场表达式不能为空"}
        for label, expr in (("入场", entry), ("出场", exit_)):
            ok, msg = check_expr(expr)
            if not ok:
                return {"ok": False, "error": f"{label}表达式无效：{msg}"}
        now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO stock_strategies VALUES (?,?,?,?,?,0,?)",
                         (sid, name, desc, entry, exit_, now))
        return {"ok": True, "id": sid, "strategies": self.list()}

    def delete(self, sid: str) -> dict:
        with closing(self._db()) as conn, conn:
            cur = conn.execute("DELETE FROM stock_strategies WHERE id=? AND is_preset=0", (str(sid or ""),))
        return {"ok": cur.rowcount > 0, "strategies": self.list()}


# ---------------------------------------------------------------------------
# Backtest Engine
# ---------------------------------------------------------------------------

def _limit_pct(code: str) -> float:
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    if digits.startswith(("688", "30")):
        return 20.0
    if digits.startswith(("92", "8")):
        return 30.0
    return 10.0


def _at_limit(open_px: float, preclose: float | None, pct: float, side: str) -> bool:
    if not preclose or preclose <= 0 or open_px <= 0:
        return False
    if side == "buy":
        return open_px >= preclose * (1.0 + pct / 100.0) - 0.005
    return open_px <= preclose * (1.0 - pct / 100.0) + 0.005


def _ols_alpha_beta(strat_eq: list[float], bench_eq: list[float]) -> tuple[float | None, float | None]:
    if len(strat_eq) < 10 or len(bench_eq) != len(strat_eq):
        return None, None
    rs = [strat_eq[i] / strat_eq[i - 1] - 1.0 for i in range(1, len(strat_eq)) if strat_eq[i - 1] > 0 and bench_eq[i - 1] > 0]
    rb = [bench_eq[i] / bench_eq[i - 1] - 1.0 for i in range(1, len(bench_eq)) if strat_eq[i - 1] > 0 and bench_eq[i - 1] > 0]
    if len(rs) < 5:
        return None, None
    ms, mb = sum(rs) / len(rs), sum(rb) / len(rb)
    var_b = sum((x - mb) ** 2 for x in rb)
    if var_b <= 1e-12:
        return None, None
    cov = sum((x - ms) * (y - mb) for x, y in zip(rs, rb))
    beta = cov / var_b
    alpha_ann = (ms - beta * mb) * TRADING_DAYS_PER_YEAR * 100.0
    return round(alpha_ann, 2), round(beta, 2)


def run_stock_backtest(params: dict, *, bars: list[dict] | None = None, bench_bars: list[dict] | None = None) -> dict:
    """Run T+1 open-fill A-share backtest with board limit-up/down blocks and benchmark alignment."""
    code = str(params.get("symbol") or params.get("code") or "600519.SH").strip().upper()
    entry_expr = normalize_expr(str(params.get("entry_expr") or "CROSS(MA5, MA20)"))
    exit_expr = normalize_expr(str(params.get("exit_expr") or "close < MA20"))
    capital = max(1000.0, float(params.get("capital") or 100000.0))
    position_pct = max(0.05, min(1.0, float(params.get("position_pct") or 1.0)))
    slippage_pct = max(0.0, min(0.02, float(params.get("slippage_pct") or 0.001)))
    bench_key = str(params.get("benchmark") or "hs300").lower()
    start_date = str(params.get("start_date") or "").strip()[:10]
    end_date = str(params.get("end_date") or "").strip()[:10]

    for label, expr in (("入场", entry_expr), ("出场", exit_expr)):
        ok, msg = check_expr(expr)
        if not ok:
            return {"ok": False, "error": f"{label}表达式不合法：{msg}"}

    if bars is None:
        res = fetch_klines(code, "1d", 400)
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "获取 K 线失败"}
        series = res["bars"]
    else:
        from .stock_analytics import enrich_indicators
        series = enrich_indicators(bars)

    series = [b for b in series if _to_f(b.get("close")) is not None]
    if len(series) < 20:
        return {"ok": False, "error": f"K 线数据不足（{len(series)} 根），至少需要 20 根"}

    window = [i for i, b in enumerate(series)
              if (not start_date or b["date"] >= start_date) and (not end_date or b["date"] <= end_date)]
    if len(window) < 10:
        return {"ok": False, "error": f"所选区间仅 {len(window)} 根 K 线，至少需要 10 根"}
    first_idx, last_idx = window[0], window[-1]
    limit_pct = _limit_pct(code)

    entry_tree = parse_expr(entry_expr, normalized=True) if entry_expr else None
    exit_tree = parse_expr(exit_expr, normalized=True) if exit_expr else None

    cash = capital
    shares = 0
    entry_cost = 0.0
    entry_date = ""
    trades: list[dict] = []
    round_trips: list[float] = []
    hold_days: list[int] = []
    equity_points: list[dict] = []
    equity_vals: list[float] = []
    pending = None
    blocked_buy = blocked_sell = 0

    for idx in range(first_idx, last_idx + 1):
        bar = series[idx]
        d_str = str(bar["date"])[:10]
        open_px = _to_f(bar.get("open")) or 0.0
        close_px = _to_f(bar.get("close")) or open_px
        preclose = _to_f(series[idx - 1].get("close")) if idx > 0 else None

        if pending and _at_limit(open_px, preclose, limit_pct, pending):
            if pending == "buy":
                blocked_buy += 1
            else:
                blocked_sell += 1
            pending = None
        elif pending and open_px > 0:
            if pending == "buy" and shares == 0:
                fill = open_px * (1.0 + slippage_pct)
                lots = int((cash * position_pct) / (fill * LOT_SIZE)) if fill > 0 else 0
                while lots > 0:
                    gross = lots * LOT_SIZE * fill
                    fee = calc_ashare_fee("buy", gross)["total"]
                    if gross + fee <= cash + 1e-9:
                        break
                    lots -= 1
                if lots > 0:
                    qty = lots * LOT_SIZE
                    gross = qty * fill
                    fee = calc_ashare_fee("buy", gross)["total"]
                    cash -= gross + fee
                    shares = qty
                    entry_cost = (gross + fee) / qty
                    entry_date = d_str
                    trades.append({"date": d_str, "side": "buy", "price": round(fill, 4), "shares": qty,
                                   "fee": fee, "amount": round(gross, 2), "pnl_pct": None, "cash_after": round(cash, 2)})
            elif pending == "sell" and shares > 0:
                fill = open_px * (1.0 - slippage_pct)
                gross = shares * fill
                fee = calc_ashare_fee("sell", gross)["total"]
                cash += gross - fee
                pnl_pct = ((gross - fee) / (entry_cost * shares) - 1.0) * 100.0 if entry_cost and shares else 0.0
                round_trips.append(pnl_pct)
                try:
                    hold_days.append((date.fromisoformat(d_str) - date.fromisoformat(entry_date)).days)
                except ValueError:
                    hold_days.append(0)
                trades.append({"date": d_str, "side": "sell", "price": round(fill, 4), "shares": shares,
                               "fee": fee, "amount": round(gross, 2), "pnl_pct": round(pnl_pct, 2), "cash_after": round(cash, 2)})
                shares = 0
                entry_cost = 0.0
                entry_date = ""
            pending = None

        if idx < last_idx:
            env = _build_env(series, idx)
            try:
                if shares == 0 and entry_tree and bool(eval_expr(entry_tree, env)):
                    pending = "buy"
                elif shares > 0 and exit_tree and bool(eval_expr(exit_tree, env)):
                    pending = "sell"
            except (ExprError, TypeError, ValueError, ZeroDivisionError, OverflowError):
                pass

        eq = cash + shares * close_px
        equity_vals.append(eq)
        equity_points.append({"date": d_str, "equity": round(eq, 2), "strategy": round(eq / capital, 6)})

    final_cap = equity_vals[-1] if equity_vals else capital
    total_ret = (final_cap / capital - 1.0) * 100.0
    days = len(equity_vals)
    ann_ret = ((final_cap / capital) ** (TRADING_DAYS_PER_YEAR / max(days, 1)) - 1.0) * 100.0 if final_cap > 0 else -100.0
    peak, mdd = equity_vals[0], 0.0
    for v in equity_vals:
        peak = max(peak, v)
        if peak > 0:
            mdd = max(mdd, (peak - v) / peak * 100.0)
    rets = [equity_vals[i] / equity_vals[i - 1] - 1.0 for i in range(1, len(equity_vals)) if equity_vals[i - 1] > 0]
    sharpe = None
    if len(rets) >= 2:
        mu = sum(rets) / len(rets)
        std = math.sqrt(sum((r - mu) ** 2 for r in rets) / len(rets))
        sharpe = round(mu / std * math.sqrt(TRADING_DAYS_PER_YEAR), 2) if std > 1e-12 else None
    wins = sum(1 for p in round_trips if p > 0)
    win_rate = round(wins / len(round_trips) * 100.0, 2) if round_trips else None
    first_c, last_c = _to_f(series[first_idx]["close"]) or 1.0, _to_f(series[last_idx]["close"]) or 1.0
    hold_ret = round((last_c / first_c - 1.0) * 100.0, 2)

    bench_info = {"key": bench_key, "name": "-", "available": False, "return_pct": None}
    alpha = beta = excess = None
    if bench_key in BENCHMARKS:
        b_sym, b_name = BENCHMARKS[bench_key]
        bench_info.update({"code": b_sym, "name": b_name})
        if bench_bars is None:
            b_res = fetch_klines(b_sym, "1d", 400)
            b_list = b_res.get("bars") or [] if b_res.get("ok") else []
        else:
            b_list = bench_bars
        b_map = {str(x["date"])[:10]: _to_f(x.get("close")) for x in b_list}
        base_b = None
        aligned_s, aligned_b = [], []
        for pt, sv in zip(equity_points, equity_vals):
            bv = b_map.get(pt["date"])
            if bv is not None and bv > 0:
                if base_b is None:
                    base_b = bv
                pt["benchmark"] = round(bv / base_b, 6)
                aligned_s.append(sv)
                aligned_b.append(bv)
        if base_b and len(aligned_b) >= 5:
            b_ret = (aligned_b[-1] / base_b - 1.0) * 100.0
            bench_info.update({"available": True, "return_pct": round(b_ret, 2), "aligned_days": len(aligned_b)})
            excess = round(total_ret - b_ret, 2)
            alpha, beta = _ols_alpha_beta(aligned_s, aligned_b)

    for pt in equity_points:
        pt.setdefault("benchmark", pt["strategy"])

    return {
        "ok": True, "symbol": code, "entry_expr": entry_expr, "exit_expr": exit_expr,
        "start_date": equity_points[0]["date"], "end_date": equity_points[-1]["date"],
        "bars": days, "initial_capital": round(capital, 2), "final_capital": round(final_cap, 2),
        "hold_return_pct": hold_ret, "benchmark": bench_info, "excess_pct": excess,
        "metrics": {
            "total_return_pct": round(total_ret, 2),
            "annual_return_pct": round(ann_ret, 2),
            "max_drawdown_pct": round(mdd, 2),
            "sharpe": sharpe, "win_rate_pct": win_rate,
            "trade_count": len(round_trips),
            "avg_hold_days": round(sum(hold_days) / len(hold_days), 1) if hold_days else None,
            "alpha_pct": alpha, "beta": beta,
        },
        "constraints": {
            "t_plus_1": True, "limit_pct": limit_pct,
            "blocked_buy_count": blocked_buy, "blocked_sell_count": blocked_sell,
            "fee_model": "佣金0.025%(最低5元)+卖出印花税0.05%+过户费0.001%",
        },
        "equity": equity_points,
        "trades": trades,
    }


def compute_xirr(cashflows: list[tuple[str, float]]) -> float | None:
    """Compute annualized XIRR (%) using Newton-Raphson with bisection fallback."""
    pts = []
    for d_str, amt in cashflows:
        try:
            pts.append((date.fromisoformat(str(d_str)[:10]), float(amt)))
        except (TypeError, ValueError):
            continue
    if len(pts) < 2:
        return None
    if not (any(a < 0 for _, a in pts) and any(a > 0 for _, a in pts)):
        return None
    pts.sort(key=lambda x: x[0])
    d0 = pts[0][0]
    years = [(d - d0).days / 365.0 for d, _ in pts]
    amts = [a for _, a in pts]

    def npv(r: float) -> float:
        return sum(a / ((1.0 + r) ** t) for a, t in zip(amts, years))

    lo, hi = -0.95, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2.0
        val = npv(mid)
        if abs(val) < 1e-6 or (hi - lo) < 1e-7:
            return round(mid * 100.0, 2)
        if npv(lo) * val <= 0:
            hi = mid
        else:
            lo = mid
    return round(((lo + hi) / 2.0) * 100.0, 2)
