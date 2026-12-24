"""Local formula and template diagnostics. No model dispatch or order execution."""
from __future__ import annotations

import ast
from contextlib import closing
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
from threading import Lock
from uuid import uuid4

from .data.ashare_public import PUBLIC_SOURCES
from .live import LiveError

_CODE_RE = re.compile(r"[a-z][a-z0-9_]{1,39}")
_SYMBOL_RE = re.compile(r"[0-9]{6}\.(?:SH|SZ)")
_ALLOWED_VARS = frozenset(("open", "high", "low", "close", "volume", "ret"))
_ALLOWED_FUNCS = frozenset((
    "ma", "ema", "std", "roc", "rsi", "zscore", "delay",
    "rank_pct", "vol_ratio", "high_max", "low_min", "abs_s",
))

SEED_FACTORS = (
    {
        "code": "mom_rev_5_20",
        "name": "短线反转×中期动量",
        "kind": "single",
        "category": "动量/反转",
        "expression": "roc(close, 20) - 0.5 * roc(close, 5)",
        "direction": 1,
        "hypothesis": "中期趋势延续叠加短期超涨超跌均值回归。",
        "origin": "builtin",
        "components": [],
    },
    {
        "code": "low_vol_quality",
        "name": "低波动率防御",
        "kind": "single",
        "category": "波动/风险",
        "expression": "-std(ret, 20)",
        "direction": 1,
        "hypothesis": "低波动异象：波动率越低的标的往往回撤更小、风险调整后收益更稳。",
        "origin": "builtin",
        "components": [],
    },
    {
        "code": "vol_price_break",
        "name": "量价位置突破",
        "kind": "single",
        "category": "量价",
        "expression": "(close - ma(close, 20)) / ma(close, 20) * vol_ratio(20)",
        "direction": 1,
        "hypothesis": "放量站上20日均线的突破信号强于缩量波动。",
        "origin": "builtin",
        "components": [],
    },
    {
        "code": "composite_alpha_core",
        "name": "核心复合多因子（动量+低波+量价）",
        "kind": "composite",
        "category": "组合因子",
        "expression": "zscore_blend(mom_rev_5_20:0.40, low_vol_quality:0.35, vol_price_break:0.25)",
        "direction": 1,
        "hypothesis": "将低相关动量反转、低波动防御和量价突破三类因子按Z-score标准化加权，降低单因子失效风险。",
        "origin": "builtin",
        "components": [
            {"code": "mom_rev_5_20", "weight": 0.40},
            {"code": "low_vol_quality", "weight": 0.35},
            {"code": "vol_price_break", "weight": 0.25},
        ],
    },
)


class FactorError(ValueError):
    def __init__(self, status: int, code: str, message: str = ""):
        self.status = status
        self.code = code
        super().__init__(message or code)


def check_horizon(value):
    if type(value) is not int or not 1 <= value <= 20:
        raise FactorError(422, "FACTOR_INVALID", "验证周期须为 1–20 的整数。")
    return value


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _op_ma(s: list[float | None], n: int) -> list[float | None]:
    n = max(1, min(120, int(n)))
    out: list[float | None] = [None] * len(s)
    for i in range(n - 1, len(s)):
        win = [v for v in s[i - n + 1:i + 1] if _is_num(v)]
        if len(win) == n:
            out[i] = sum(win) / n
    return out


def _op_ema(s: list[float | None], n: int) -> list[float | None]:
    n = max(1, min(120, int(n)))
    k = 2.0 / (n + 1.0)
    out: list[float | None] = [None] * len(s)
    prev = None
    for i, v in enumerate(s):
        if not _is_num(v):
            continue
        prev = v if prev is None else (v * k + prev * (1.0 - k))
        out[i] = prev
    return out


def _op_std(s: list[float | None], n: int) -> list[float | None]:
    n = max(2, min(120, int(n)))
    out: list[float | None] = [None] * len(s)
    for i in range(n - 1, len(s)):
        win = [v for v in s[i - n + 1:i + 1] if _is_num(v)]
        if len(win) == n:
            m = sum(win) / n
            out[i] = math.sqrt(sum((x - m) ** 2 for x in win) / (n - 1))
    return out


def _op_delay(s: list[float | None], n: int) -> list[float | None]:
    n = max(1, min(120, int(n)))
    return [None] * min(n, len(s)) + s[:-n] if n < len(s) else [None] * len(s)


def _op_roc(s: list[float | None], n: int) -> list[float | None]:
    n = max(1, min(120, int(n)))
    out: list[float | None] = [None] * len(s)
    for i in range(n, len(s)):
        a, b = s[i - n], s[i]
        if _is_num(a) and _is_num(b) and a != 0:
            out[i] = (b - a) / a
    return out


def _op_zscore(s: list[float | None], n: int) -> list[float | None]:
    n = max(5, min(120, int(n)))
    out: list[float | None] = [None] * len(s)
    for i in range(n - 1, len(s)):
        win = [v for v in s[i - n + 1:i + 1] if _is_num(v)]
        if len(win) >= max(5, n // 2) and _is_num(s[i]):
            m = sum(win) / len(win)
            sd = math.sqrt(sum((x - m) ** 2 for x in win) / len(win))
            out[i] = (s[i] - m) / sd if sd > 1e-12 else 0.0
    return out


def _op_rank_pct(s: list[float | None], n: int) -> list[float | None]:
    n = max(5, min(120, int(n)))
    out: list[float | None] = [None] * len(s)
    for i in range(n - 1, len(s)):
        cur = s[i]
        win = [v for v in s[i - n + 1:i + 1] if _is_num(v)]
        if _is_num(cur) and len(win) >= max(5, n // 2):
            out[i] = sum(1 for v in win if v <= cur) / len(win)
    return out


def _op_rsi(close: list[float | None], n: int) -> list[float | None]:
    n = max(2, min(60, int(n)))
    out: list[float | None] = [None] * len(close)
    for i in range(n, len(close)):
        gains, losses = 0.0, 0.0
        ok = True
        for j in range(i - n + 1, i + 1):
            if not (_is_num(close[j]) and _is_num(close[j - 1])):
                ok = False
                break
            diff = close[j] - close[j - 1]
            if diff >= 0:
                gains += diff
            else:
                losses -= diff
        if ok:
            out[i] = 50.0 if gains + losses == 0 else 100.0 * gains / (gains + losses)
    return out


def _op_high_max(high: list[float | None], n: int) -> list[float | None]:
    n = max(2, min(120, int(n)))
    out: list[float | None] = [None] * len(high)
    for i in range(n - 1, len(high)):
        win = [v for v in high[i - n + 1:i + 1] if _is_num(v)]
        if len(win) == n:
            out[i] = max(win)
    return out


def _op_low_min(low: list[float | None], n: int) -> list[float | None]:
    n = max(2, min(120, int(n)))
    out: list[float | None] = [None] * len(low)
    for i in range(n - 1, len(low)):
        win = [v for v in low[i - n + 1:i + 1] if _is_num(v)]
        if len(win) == n:
            out[i] = min(win)
    return out


def _op_vol_ratio(volume: list[float | None], n: int) -> list[float | None]:
    avg = _op_ma(volume, n)
    out: list[float | None] = [None] * len(volume)
    for i in range(len(volume)):
        if _is_num(volume[i]) and _is_num(avg[i]) and avg[i] > 0:
            out[i] = volume[i] / avg[i]
    return out


def _op_abs(s: list[float | None]) -> list[float | None]:
    return [abs(v) if _is_num(v) else None for v in s]


def _series_binop(left, right, fn, length: int) -> list[float | None]:
    out: list[float | None] = [None] * length
    for i in range(length):
        a = left[i] if isinstance(left, list) else left
        b = right[i] if isinstance(right, list) else right
        if _is_num(a) and _is_num(b):
            try:
                val = fn(float(a), float(b))
                out[i] = val if math.isfinite(val) else None
            except ZeroDivisionError:
                out[i] = None
    return out


def validate_expression(expr: str) -> str:
    if not isinstance(expr, str) or not 1 <= len(expr.strip()) <= 240:
        raise FactorError(422, "FACTOR_EXPR_INVALID", "因子表达式长度需在 1–240 字符之间。")
    expr = expr.strip()
    try:
        tree = ast.parse(expr, mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        raise FactorError(422, "FACTOR_EXPR_INVALID", "因子表达式语法无效。") from None

    node_count = 0
    for node in ast.walk(tree):
        node_count += 1
        if node_count > 80:
            raise FactorError(422, "FACTOR_EXPR_INVALID", "表达式过于复杂。")
        if isinstance(node, (ast.Expression, ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd)):
            continue
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            continue
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool) and _is_num(node.value):
            continue
        if isinstance(node, ast.Name) and (node.id in _ALLOWED_VARS or node.id in _ALLOWED_FUNCS):
            continue
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS or node.keywords:
                raise FactorError(422, "FACTOR_EXPR_INVALID", "表达式包含未允许的函数或关键字参数。")
            continue
        raise FactorError(422, "FACTOR_EXPR_INVALID", f"表达式包含不允许的语法：{type(node).__name__}")
    return expr


def evaluate_expression(expr: str, series_map: dict[str, list[float | None]]) -> list[float | None]:
    clean = validate_expression(expr)
    tree = ast.parse(clean, mode="eval")
    length = len(series_map["close"])

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in series_map:
                return series_map[node.id]
            raise FactorError(422, "FACTOR_EXPR_INVALID", f"未知变量：{node.id}")
        if isinstance(node, ast.UnaryOp):
            operand = _eval(node.operand)
            if isinstance(node.op, ast.UAdd):
                return operand
            if isinstance(operand, list):
                return [-v if _is_num(v) else None for v in operand]
            return -operand
        if isinstance(node, ast.BinOp):
            left, right = _eval(node.left), _eval(node.right)
            ops = {
                ast.Add: lambda a, b: a + b,
                ast.Sub: lambda a, b: a - b,
                ast.Mult: lambda a, b: a * b,
                ast.Div: lambda a, b: a / b if abs(b) > 1e-12 else float("nan"),
            }
            return _series_binop(left, right, ops[type(node.op)], length)
        if isinstance(node, ast.Call):
            name = node.func.id
            args = [_eval(a) for a in node.args]
            if name != "abs_s" and (not args or not _is_num(args[-1])
                                    or not 1 <= args[-1] <= 120 or not float(args[-1]).is_integer()):
                raise FactorError(422, "FACTOR_EXPR_INVALID", "窗口须为 1–120 的整数。")
            try:
                if name == "ma" and len(args) == 2 and isinstance(args[0], list):
                    return _op_ma(args[0], int(args[1]))
                if name == "ema" and len(args) == 2 and isinstance(args[0], list):
                    return _op_ema(args[0], int(args[1]))
                if name == "std" and len(args) == 2 and isinstance(args[0], list):
                    return _op_std(args[0], int(args[1]))
                if name == "roc" and len(args) == 2 and isinstance(args[0], list):
                    return _op_roc(args[0], int(args[1]))
                if name == "zscore" and len(args) == 2 and isinstance(args[0], list):
                    return _op_zscore(args[0], int(args[1]))
                if name == "delay" and len(args) == 2 and isinstance(args[0], list):
                    return _op_delay(args[0], int(args[1]))
                if name == "rank_pct" and len(args) == 2 and isinstance(args[0], list):
                    return _op_rank_pct(args[0], int(args[1]))
                if name == "rsi" and len(args) == 1:
                    return _op_rsi(series_map["close"], int(args[0]))
                if name == "vol_ratio" and len(args) == 1:
                    return _op_vol_ratio(series_map["volume"], int(args[0]))
                if name == "high_max" and len(args) == 1:
                    return _op_high_max(series_map["high"], int(args[0]))
                if name == "low_min" and len(args) == 1:
                    return _op_low_min(series_map["low"], int(args[0]))
                if name == "abs_s" and len(args) == 1 and isinstance(args[0], list):
                    return _op_abs(args[0])
            except (TypeError, ValueError):
                pass
            raise FactorError(422, "FACTOR_EXPR_INVALID", f"函数 {name} 参数不正确。")
        raise FactorError(422, "FACTOR_EXPR_INVALID")

    res = _eval(tree)
    return res if isinstance(res, list) else [float(res)] * length


def _ranks(values: list[float]) -> list[float]:
    n = len(values)
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 5 or n != len(ys):
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    dy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if dx < 1e-12 or dy < 1e-12:
        return None
    return num / (dx * dy)


def _spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 5 or len(xs) != len(ys):
        return None
    return _pearson(_ranks(xs), _ranks(ys))


def build_series_map(daily_items: list[dict]) -> tuple[list[str], dict[str, list[float | None]]]:
    dates: list[str] = []
    opens: list[float | None] = []
    highs: list[float | None] = []
    lows: list[float | None] = []
    closes: list[float | None] = []
    volumes: list[float | None] = []
    rets: list[float | None] = []
    prev_c = None
    for row in daily_items:
        try:
            c = float(row["close"])
            o = float(row["open"])
            h = float(row["high"])
            lo = float(row["low"])
            v = float(row["volume"])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise FactorError(422, "FACTOR_HISTORY_INVALID") from None
        day = row.get("trading_date")
        try:
            valid_day = isinstance(day, str) and date.fromisoformat(day).isoformat() == day
        except ValueError:
            valid_day = False
        if (not valid_day or (dates and day <= dates[-1])
                or not all(_is_num(x) and x > 0 for x in (c, o, h, lo, v))
                or not lo <= min(c, o) <= max(c, o) <= h):
            raise FactorError(422, "FACTOR_HISTORY_INVALID", "历史日线日期或量价不合法。")
        dates.append(day)
        opens.append(o)
        highs.append(h)
        lows.append(lo)
        closes.append(c)
        volumes.append(v)
        rets.append((c - prev_c) / prev_c if prev_c and prev_c > 0 else None)
        prev_c = c
    return dates, {
        "open": opens, "high": highs, "low": lows,
        "close": closes, "volume": volumes, "ret": rets,
    }


def validate_series(factor_vals: list[float | None], closes: list[float | None],
                    *, horizon: int = 5, direction: int = 1, symbol: str = "") -> dict:
    h = check_horizon(horizon)
    sign = -1.0 if direction < 0 else 1.0
    pairs: list[tuple[float, float, int]] = []
    for i in range(len(factor_vals) - h):
        fv = factor_vals[i]
        c0 = closes[i]
        c1 = closes[i + h]
        if _is_num(fv) and _is_num(c0) and _is_num(c1) and c0 > 0:
            pairs.append((fv * sign, (c1 - c0) / c0 * 100.0, i))

    split = int(len(pairs) * 0.7)
    outs = pairs[split:]
    # Training labels must mature strictly before the first held-out bar.
    ins = [p for p in pairs[:split] if p[2] + h < outs[0][2]]
    if len(pairs) < 35 or len(ins) < 15 or len(outs) < 10:
        return {
            "ok": False, "symbol": symbol, "horizon": h, "samples": len(pairs),
            "verdict": "样本不足", "rank_ic": None, "icir": None,
            "in_sample_ic": None, "out_of_sample_ic": None,
            "top_bottom_spread_pct": None, "hit_rate_pct": None,
        }

    chunk_ics = []
    for start in range(0, len(pairs), 20):
        chunk = pairs[start:start + 20]
        if len(chunk) >= 10:
            ic = _spearman([p[0] for p in chunk], [p[1] for p in chunk])
            if ic is not None:
                chunk_ics.append(ic)
    rank_ic = _spearman([p[0] for p in pairs], [p[1] for p in pairs])
    ic_mean = (sum(chunk_ics) / len(chunk_ics)) if chunk_ics else rank_ic
    icir = None
    if len(chunk_ics) >= 2:
        sd = math.sqrt(sum((x - ic_mean) ** 2 for x in chunk_ics) / len(chunk_ics))
        icir = (ic_mean / sd) if sd > 1e-9 else None

    in_ic = _spearman([p[0] for p in ins], [p[1] for p in ins])
    out_ic = _spearman([p[0] for p in outs], [p[1] for p in outs])

    ordered = sorted(pairs, key=lambda p: p[0])
    q = max(5, len(ordered) // 4)
    bottom_ret = sum(p[1] for p in ordered[:q]) / q
    top_ret = sum(p[1] for p in ordered[-q:]) / q
    spread = top_ret - bottom_ret
    hit_rate = sum(1 for p in ordered[-q:] if p[1] > 0) / q * 100.0

    if rank_ic is None or out_ic is None or in_ic is None:
        spread = hit_rate = top_ret = bottom_ret = None
        verdict = "证据不足"
    elif rank_ic <= -0.05 and out_ic < 0:
        verdict = "反向因子（可反转方向）"
    elif in_ic is not None and in_ic >= 0.08 and out_ic < 0:
        verdict = "样本外衰减（疑似过拟合）"
    elif rank_ic >= 0.05 and out_ic >= 0.02 and spread > 0:
        verdict = "有效候选"
    elif rank_ic >= 0.02 and out_ic > 0 and spread > 0:
        verdict = "弱有效"
    else:
        verdict = "无明显区分度"

    r = lambda v, d=4: round(v, d) if _is_num(v) else None
    return {
        "ok": True,
        "symbol": symbol,
        "horizon": h,
        "samples": len(pairs),
        "train_samples": len(ins), "test_samples": len(outs), "purged_samples": split - len(ins),
        "rank_ic": r(rank_ic, 4),
        "chunk_ic_mean": r(ic_mean, 4),
        "icir": r(icir, 3),
        "in_sample_ic": r(in_ic, 4),
        "out_of_sample_ic": r(out_ic, 4),
        "top_return_pct": r(top_ret, 2),
        "bottom_return_pct": r(bottom_ret, 2),
        "top_bottom_spread_pct": r(spread, 2),
        "hit_rate_pct": r(hit_rate, 1),
        "verdict": verdict,
        "validated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


class FactorPool:
    """Persist definitions locally. Only an explicitly injected history reader can fetch data."""

    def __init__(self, state_dir: Path, *, history_reader=None):
        self.db_path = Path(state_dir) / "factors.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._history_reader = history_reader
        self._lock = Lock()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=5)

    def _init_db(self) -> None:
        with self._lock, closing(self._conn()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS factors (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    category TEXT NOT NULL,
                    expression TEXT NOT NULL,
                    direction INTEGER NOT NULL,
                    hypothesis TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    components_json TEXT NOT NULL,
                    last_validation_json TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            if db.execute("SELECT COUNT(*) FROM factors").fetchone()[0] == 0:
                for seed in SEED_FACTORS:
                    db.execute(
                        "INSERT OR IGNORE INTO factors VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            seed["code"], seed["name"], seed["kind"], seed["category"],
                            seed["expression"], seed["direction"], seed["hypothesis"],
                            seed["origin"], json.dumps(seed["components"], ensure_ascii=False),
                            None, now,
                        ),
                    )

    @staticmethod
    def _row_to_dict(row) -> dict:
        last = json.loads(row[9]) if row[9] else None
        return {
            "code": row[0],
            "name": row[1],
            "kind": row[2],
            "category": row[3],
            "expression": row[4],
            "direction": row[5],
            "hypothesis": row[6],
            "origin": row[7],
            "components": json.loads(row[8] or "[]"),
            "last_validation": last if last and last.get("method") == "purged-v1" else None,
            "created_at": row[10],
        }

    def list_factors(self) -> dict:
        with self._lock, closing(self._conn()) as db:
            rows = db.execute(
                "SELECT code,name,kind,category,expression,direction,hypothesis,origin,"
                "components_json,last_validation_json,created_at FROM factors "
                "ORDER BY CASE kind WHEN 'composite' THEN 0 ELSE 1 END, created_at DESC"
            ).fetchall()
        items = [self._row_to_dict(r) for r in rows]
        return {
            "items": items,
            "operators": sorted(_ALLOWED_FUNCS),
            "variables": sorted(_ALLOWED_VARS),
        }

    def _get_factor(self, code: str) -> dict | None:
        with self._lock, closing(self._conn()) as db:
            row = db.execute(
                "SELECT code,name,kind,category,expression,direction,hypothesis,origin,"
                "components_json,last_validation_json,created_at FROM factors WHERE code=?",
                (code,),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def _fetch_history(self, symbol: str) -> tuple[list[str], dict[str, list[float | None]]]:
        if not isinstance(symbol, str) or not _SYMBOL_RE.fullmatch(symbol):
            raise FactorError(422, "FACTOR_SYMBOL_INVALID", "请填写 6 位 A 股代码，例如 600000.SH。")
        if self._history_reader is None:
            raise FactorError(403, "FACTOR_HISTORY_DISABLED", "未启用公开历史日线，仍可保存公式。")
        try:
            daily = self._history_reader(symbol)
        except LiveError as exc:
            if exc.code == "PUBLIC_ASHARE_NOT_ENABLED":
                raise FactorError(403, "FACTOR_HISTORY_DISABLED", "需要部署端授权并启用 A 股公开备源才能验证。") from None
            raise FactorError(503, "FACTOR_DATA_UNAVAILABLE", "历史日线暂不可用。") from None
        if (not isinstance(daily, dict) or daily.get("instrument_id") != symbol
                or daily.get("source") not in PUBLIC_SOURCES or daily.get("market") != "CN_A"
                or daily.get("currency") != "CNY" or daily.get("interval") != "1d"
                or daily.get("freshness") == "stale" or daily.get("kind") != "daily" or daily.get("adjust") != "none"
                or daily.get("synthetic") is not False or daily.get("stale") or daily.get("fallback")
                or not isinstance(daily.get("items"), list) or len(daily["items"]) > 240):
            raise FactorError(422, "FACTOR_HISTORY_INVALID")
        dates, series = build_series_map(daily.get("items") or [])
        if len(dates) < 60:
            raise FactorError(422, "FACTOR_INSUFFICIENT_HISTORY", "历史交易日少于 60 根，无法做样本外验证。")
        return dates, series, daily["source"]

    def _compute_factor_values(self, factor: dict, series: dict[str, list[float | None]]) -> list[float | None]:
        if factor["kind"] == "single":
            return evaluate_expression(factor["expression"], series)
        comps = factor.get("components") or []
        if not comps:
            raise FactorError(422, "FACTOR_INVALID", "组合因子缺少子因子列表。")
        if factor["origin"] not in ("builtin", "fixed_v1"):
            raise FactorError(422, "FACTOR_LEGACY_WEIGHTS", "旧组合权重来源未知，请按固定权重重建。")
        length = len(series["close"])
        total_w = sum(abs(float(c.get("weight", 0))) for c in comps)
        if total_w <= 0:
            raise FactorError(422, "FACTOR_INVALID", "组合因子权重之和必须大于 0。")
        blended: list[float | None] = [0.0] * length
        valid_counts = [0] * length
        for comp in comps:
            sub = self._get_factor(str(comp.get("code", "")))
            if not sub or sub["kind"] != "single":
                raise FactorError(422, "FACTOR_COMPONENT_MISSING", "组合缺少子因子。")
            w = float(comp.get("weight", 0)) / total_w
            sign = -1.0 if sub.get("direction", 1) < 0 else 1.0
            vals = _op_zscore([v * sign if _is_num(v) else None
                               for v in evaluate_expression(sub["expression"], series)], 20)
            for i, v in enumerate(vals):
                if _is_num(v):
                    blended[i] = (blended[i] or 0.0) + v * w
                    valid_counts[i] += 1
        need = len(comps)
        return [blended[i] if valid_counts[i] >= need else None for i in range(length)]

    def create_single(self, body: dict, *, origin="manual") -> dict:
        code = str(body.get("code") or "").strip().lower()
        name = str(body.get("name") or "").strip()[:48]
        category = str(body.get("category") or "自定义").strip()[:24]
        hypothesis = str(body.get("hypothesis") or "").strip()[:240]
        direction = body.get("direction", 1)
        if type(direction) is not int or direction not in (-1, 1):
            raise FactorError(422, "FACTOR_INVALID", "方向只能为 1 或 -1。")
        if not _CODE_RE.fullmatch(code) or not name:
            raise FactorError(422, "FACTOR_INVALID", "因子编码需为小写字母/数字/下划线（2–40位），且名称不能为空。")
        expr = validate_expression(body.get("expression"))
        evaluate_expression(expr, {var: [] for var in _ALLOWED_VARS})
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        with self._lock, closing(self._conn()) as db, db:
            if db.execute("SELECT 1 FROM factors WHERE code=?", (code,)).fetchone():
                raise FactorError(409, "FACTOR_DUPLICATE", "编码已存在，请更换编码。")
            db.execute(
                "INSERT INTO factors VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (code, name, "single", category, expr, direction, hypothesis, origin, "[]", None, now),
            )
        return self._get_factor(code)

    def create_composite(self, body: dict) -> dict:
        code = str(body.get("code") or f"combo_{uuid4().hex[:6]}").strip().lower()
        name = str(body.get("name") or "自定义组合因子").strip()[:48]
        weight_mode = str(body.get("weight_mode") or "equal")
        raw_comps = body.get("components")
        symbol = body.get("symbol")
        horizon = check_horizon(body.get("horizon", 5))
        if symbol is not None and (not isinstance(symbol, str) or not _SYMBOL_RE.fullmatch(symbol)):
            raise FactorError(422, "FACTOR_SYMBOL_INVALID")
        if weight_mode not in ("equal", "manual"):
            raise FactorError(422, "FACTOR_WEIGHT_DISABLED", "只支持等权或事先指定的固定权重。")
        if not _CODE_RE.fullmatch(code):
            raise FactorError(422, "FACTOR_INVALID", "组合因子编码格式无效。")
        if not isinstance(raw_comps, list) or not 2 <= len(raw_comps) <= 8:
            raise FactorError(422, "FACTOR_INVALID", "请至少选择 2 个（最多 8 个）单因子合成组合因子。")
        resolved = []
        for item in raw_comps:
            sub_code = str(item.get("code") if isinstance(item, dict) else item).strip()
            sub = self._get_factor(sub_code)
            if not sub or sub["kind"] != "single":
                raise FactorError(422, "FACTOR_INVALID", f"子因子不存在或不是单因子：{sub_code}")
            w = item.get("weight", 1.0) if isinstance(item, dict) else 1.0
            if not _is_num(w) or not 0.01 <= w <= 100 or any(x["code"] == sub_code for x, _ in resolved):
                raise FactorError(422, "FACTOR_INVALID", "请检查权重和重复子因子。")
            resolved.append((sub, w))

        if weight_mode == "equal":
            w = round(1.0 / len(resolved), 4)
            components = [{"code": sub["code"], "weight": w} for sub, _ in resolved]
        else:
            total = sum(w for _, w in resolved)
            components = [{"code": sub["code"], "weight": w / total}
                          for sub, w in resolved]

        expr = "zscore_blend(" + ", ".join(f"{c['code']}:{c['weight']:.2f}" for c in components) + ")"
        hypothesis = str(body.get("hypothesis") or f"按 {weight_mode} 权重合成 {len(components)} 个标准化单因子。").strip()[:240]
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        with self._lock, closing(self._conn()) as db, db:
            if db.execute("SELECT 1 FROM factors WHERE code=?", (code,)).fetchone():
                raise FactorError(409, "FACTOR_DUPLICATE", "编码已存在，请更换编码。")
            db.execute(
                "INSERT INTO factors VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (code, name, "composite", "组合因子", expr, 1, hypothesis, "fixed_v1",
                 json.dumps(components, ensure_ascii=False), None, now),
            )
        if symbol is None:
            return {"factor": self._get_factor(code), "validation": None}
        try:
            validation = self.validate_factor(code, symbol, horizon=horizon)
            return {"factor": self._get_factor(code), "validation": validation}
        except FactorError:
            return {"factor": self._get_factor(code), "validation": None}

    def delete_factor(self, code: str) -> dict:
        if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
            raise FactorError(422, "FACTOR_INVALID")
        with self._lock, closing(self._conn()) as db, db:
            for (raw,) in db.execute("SELECT components_json FROM factors WHERE kind='composite'"):
                if any(c["code"] == code for c in json.loads(raw)):
                    raise FactorError(409, "FACTOR_IN_USE", "请先移除引用该因子的组合。")
            deleted = db.execute("DELETE FROM factors WHERE code=?", (code,)).rowcount
        return {"deleted": bool(deleted), "code": code}

    def validate_factor(self, code: str, symbol: str, *, horizon: int = 5) -> dict:
        check_horizon(horizon)
        factor = self._get_factor(code)
        if not factor:
            raise FactorError(404, "FACTOR_NOT_FOUND", "找不到该因子。")
        dates, series, source = self._fetch_history(symbol)
        vals = self._compute_factor_values(factor, series)
        report = validate_series(vals, series["close"], horizon=horizon,
                                 direction=factor["direction"], symbol=symbol)
        report.update(method="purged-v1", source=source, through=dates[-1])
        with self._lock, closing(self._conn()) as db, db:
            db.execute(
                "UPDATE factors SET last_validation_json=? WHERE code=?",
                (json.dumps(report, ensure_ascii=False), code),
            )
        return report

    def correlation_matrix(self, codes: list[str], symbol: str) -> dict:
        if not isinstance(codes, list) or not 2 <= len(codes) <= 8:
            raise FactorError(422, "FACTOR_INVALID", "请选择 2–8 个因子计算相关性。")
        if (not all(isinstance(c, str) and _CODE_RE.fullmatch(c) and self._get_factor(c) for c in codes)
                or len(set(codes)) != len(codes)):
            raise FactorError(422, "FACTOR_INVALID")
        _, series, _ = self._fetch_history(symbol)
        computed = {}
        labels = []
        for code in codes:
            f = self._get_factor(str(code))
            if not f:
                continue
            computed[f["code"]] = self._compute_factor_values(f, series)
            labels.append({"code": f["code"], "name": f["name"]})
        ordered_codes = [x["code"] for x in labels]
        matrix = []
        high_pairs = []
        for i, c1 in enumerate(ordered_codes):
            row = []
            for j, c2 in enumerate(ordered_codes):
                if i == j:
                    row.append(1.0)
                    continue
                paired = [(a, b) for a, b in zip(computed[c1], computed[c2]) if _is_num(a) and _is_num(b)]
                corr = _spearman([p[0] for p in paired], [p[1] for p in paired]) if len(paired) >= 20 else None
                val = round(corr, 3) if corr is not None else None
                row.append(val)
                if j > i and val is not None and abs(val) >= 0.7:
                    high_pairs.append({"left": c1, "right": c2, "corr": val})
            matrix.append(row)
        return {"symbol": symbol, "factors": labels, "matrix": matrix, "high_correlation_pairs": high_pairs}

    def mine_templates(self, *, symbol: str, horizon: int = 5) -> dict:
        check_horizon(horizon)
        dates, series, source = self._fetch_history(symbol)
        candidates = [
            {
                "code": "ai_rsi_rev_14",
                "name": "RSI 超买超卖反转",
                "category": "动量/反转",
                "direction": -1,
                "hypothesis": "短期 RSI 偏高时易出现均值回归回撤，偏低时具反弹弹性。",
                "expression": "rsi(14)",
            },
            {
                "code": "ai_range_pos_20",
                "name": "20日价格分位位置",
                "category": "均线趋势",
                "direction": 1,
                "hypothesis": "价格处于近20日高低区间的位置反映短期相对强弱。",
                "expression": "(close - low_min(20)) / (high_max(20) - low_min(20))",
            },
            {
                "code": "ai_z_mom_10",
                "name": "10日收益Z-score",
                "category": "动量/反转",
                "direction": -1,
                "hypothesis": "极端短期收益偏离历史均值后倾向于向中枢收敛。",
                "expression": "zscore(roc(close, 10), 40)",
            },
        ]

        results = []
        for cand in candidates:
            raw_code = cand["code"]
            if self._get_factor(raw_code):
                results.append({"code": raw_code, "accepted": False, "reason": "已有同名因子，未覆盖。"})
                continue
            try:
                expr = validate_expression(str(cand.get("expression") or ""))
                vals = evaluate_expression(expr, series)
            except FactorError as exc:
                results.append({"code": raw_code, "name": cand.get("name"), "accepted": False, "reason": str(exc)})
                continue
            direction = -1 if int(cand.get("direction", 1)) < 0 else 1
            report = validate_series(vals, series["close"], horizon=horizon, direction=direction, symbol=symbol)
            report.update(method="purged-v1", source=source, through=dates[-1])
            saved = self.create_single(cand, origin="ai_seed")
            with self._lock, closing(self._conn()) as db, db:
                db.execute(
                    "UPDATE factors SET last_validation_json=? WHERE code=?",
                    (json.dumps(report, ensure_ascii=False), saved["code"]),
                )
            results.append({
                "code": saved["code"],
                "name": saved["name"],
                "expression": expr,
                "direction": direction,
                "hypothesis": saved["hypothesis"],
                "accepted": True,
                "validation": report,
            })

        return {
            "mode": "fallback_templates",
            "symbol": symbol,
            "horizon": horizon,
            "mined": results,
            "pool": self.list_factors()["items"],
        }
