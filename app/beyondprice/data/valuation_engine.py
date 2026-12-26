"""Deterministic financial valuation, quality, risk & cross-check engine (stdlib only).

Why this exists:
General-purpose LLMs are weak at exact arithmetic, unit alignment, volatility
calculation, and reproducible scenario math. BeyondPrice computes every key
financial ratio, scenario valuation range, risk metric, and falsification
threshold deterministically using Decimal math so every number in an
institutional report is auditable, reproducible, and anchored to evidence IDs.

Compliance note:
Scenario outputs are formula-driven sensitivity ranges, NEVER single-point
target prices or personalized buy/sell recommendations.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math


def _d(raw) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        v = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    return v if v.is_finite() else None


def _fmt(val: Decimal | None, places: str = "0.01") -> str | None:
    if val is None or not val.is_finite():
        return None
    try:
        return format(val.quantize(Decimal(places), rounding=ROUND_HALF_UP), "f")
    except (InvalidOperation, ArithmeticError):
        return None


def _pct(num: Decimal | None, den: Decimal | None) -> Decimal | None:
    if num is None or den is None or den == 0:
        return None
    return (num / den) * Decimal("100")


def _scenario_table(label: str, metric_name: str, multiple: Decimal, price: Decimal,
                    basis_note: str, factors: tuple[tuple[str, Decimal], ...]) -> dict | None:
    if multiple <= 0 or price <= 0:
        return None
    implied_base = price / multiple
    if implied_base <= 0:
        return None
    rows = []
    for name, factor in factors:
        mult = multiple * factor
        est = implied_base * mult
        upside = _pct(est - price, price)
        rows.append({
            "scenario": name,
            "multiple_assumption": _fmt(mult),
            "implied_value_cny": _fmt(est),
            "vs_current_pct": _fmt(upside),
        })
    return {
        "method": label,
        "metric": metric_name,
        "current_multiple": _fmt(multiple),
        "implied_per_share_base": _fmt(implied_base, "0.0001"),
        "formula": f"隐含估值 = (现价 / 当前{metric_name}) × 情景{metric_name}倍数",
        "basis_note": basis_note,
        "scenarios": rows,
    }


def compute_valuation_scenarios(valuation: dict | None, quote: dict | None) -> dict | None:
    """Compute Bear / Base / Bull sensitivity ranges using PE and PB anchors."""
    price = _d((valuation or {}).get("last_price")) or _d((quote or {}).get("last_price"))
    if price is None or price <= 0:
        return None
    pe = _d((valuation or {}).get("pe_ttm"))
    pe_label = "PE TTM" if pe is not None else "动态 PE"
    if pe is None:
        pe = _d((valuation or {}).get("pe_dynamic"))
    pb = _d((valuation or {}).get("pb"))
    factors = (
        ("保守 (Bear -15%)", Decimal("0.85")),
        ("中性 (Base 0%)", Decimal("1.00")),
        ("乐观 (Bull +15%)", Decimal("1.15")),
    )
    methods = []
    if pe is not None and pe > 0:
        tbl = _scenario_table(
            "PE 倍数情景法", "PE", pe, price,
            f"固定由现价和{pe_label}反推的每股收益，仅改变倍数 ±15%，不独立验证价值。",
            factors,
        )
        if tbl:
            methods.append(tbl)
    if pb is not None and pb > 0:
        note = ("以当前 PB 隐含每股净资产为基准做 ±15% 估值弹性测算。"
                + (" 低 PB 本身不能证明低估。" if pb < Decimal("1.0") else ""))
        tbl = _scenario_table("PB 倍数情景法", "PB", pb, price, note, factors)
        if tbl:
            methods.append(tbl)
    if not methods:
        return None
    return {
        "current_price_cny": _fmt(price),
        "pe_used": _fmt(pe) if pe is not None and pe > 0 else None,
        "pb_used": _fmt(pb) if pb is not None and pb > 0 else None,
        "float_market_cap_yi": _fmt(_d((valuation or {}).get("float_market_cap_yi"))),
        "total_market_cap_yi": _fmt(_d((valuation or {}).get("total_market_cap_yi"))),
        "methods": methods,
        "disclaimer": "确定性公式敏感性区间测算，非单一目标价，不构成买卖建议。",
    }


def _latest_matching_period(items: list[dict], target_period: str | None = None) -> dict | None:
    if not isinstance(items, list):
        return None
    eligible = [row for row in items if isinstance(row, dict) and isinstance(row.get("period_end"), str)
                and (target_period is None or row["period_end"] == target_period)]
    return max(eligible, key=lambda row: row["period_end"], default=None)


def annual_bridge(income, balance, cash):
    """Work only from projected annual rows with local evidence IDs, never model output."""
    records = [r for r in (income, balance, cash) if r]
    periods = sorted({item["period_end"] for r in records for item in r["items"]}, reverse=True)
    result = []
    previous = None
    for period in reversed(periods[:3]):
        rows = [_latest_matching_period((r or {}).get("items", []), period) or {}
                for r in (income, balance, cash)]
        inc, bal, cf = rows
        rev = _d(inc.get("operating_income"))
        op = _d(inc.get("operating_profit"))
        ni = _d(inc.get("parent_holder_net_profit"))
        ocf = _d(cf.get("act_cash_flow_net"))
        capex = _d(cf.get("pay_fixed_assets_etc_cash"))
        margin = op / rev if rev is not None and rev > 0 and op is not None else None
        item = {"period": period, "inputs": [r["evidence_id"] for r in rows if r],
                "revenue": _fmt(rev), "op": _fmt(op), "parent_profit": _fmt(ni),
                "margin_pct": _fmt(margin * 100) if margin is not None else None,
                "ocf": _fmt(ocf), "receivables": _fmt(_d(bal.get("accounts_receivable"))),
                "capex": _fmt(capex) if capex is not None and capex >= 0 else None,
                "cash_after_capex": _fmt(ocf - capex) if ocf is not None and capex is not None and capex >= 0 else None}
        year = int(period[:4])
        if previous and previous[0] == year - 1 and inc.get("disclosed_date") and rev is not None:
            _, base, base_op, base_margin, base_ni, base_id = previous
            if base is not None and base > 0:
                item["prior_income"] = base_id
                item["revenue_yoy_pct"] = _fmt(_pct(rev - base, base))
                if base_ni is not None and base_ni > 0 and ni is not None and ni >= 0:
                    item["profit_yoy_pct"] = _fmt(_pct(ni - base_ni, base_ni))
                if margin is not None and base_margin is not None:
                    scale = (rev - base) * base_margin
                    item.update(op_change=_fmt(op - base_op), scale_effect=_fmt(scale),
                                margin_effect=_fmt(op - base_op - scale),
                                margin_change_pp=_fmt((margin - base_margin) * 100))
        previous = (year, rev, op, margin, ni, inc.get("evidence_id")) if inc.get("disclosed_date") else None
        result.append({k: v for k, v in item.items() if v is not None})
    return result


def compute_financial_quality(income: dict | None, balance: dict | None, cash: dict | None) -> dict | None:
    """Audit cash conversion, leverage, ROE, and operating margin on matching period."""
    inc_items = (income or {}).get("items") or []
    bal_items = (balance or {}).get("items") or []
    cf_items = (cash or {}).get("items") or []
    inc_row = _latest_matching_period(inc_items)
    anchor = inc_row or _latest_matching_period(bal_items) or _latest_matching_period(cf_items)
    period_end = anchor.get("period_end") if anchor else None
    bal_row = _latest_matching_period(bal_items, period_end)
    cf_row = _latest_matching_period(cf_items, period_end)
    if not inc_row and not bal_row and not cf_row:
        return None

    rev = _d((inc_row or {}).get("operating_income"))
    op_profit = _d((inc_row or {}).get("operating_profit"))
    net_profit = _d((inc_row or {}).get("parent_holder_net_profit"))
    assets = _d((bal_row or {}).get("assets_total"))
    debt = _d((bal_row or {}).get("total_debt"))
    equity = _d((bal_row or {}).get("holder_equity_total"))
    ocf = _d((cf_row or {}).get("act_cash_flow_net"))

    same_period = bool(
        period_end
        and (not bal_row or bal_row.get("period_end") == period_end)
        and (not cf_row or cf_row.get("period_end") == period_end)
    )

    same_cash_source = (income or {}).get("source") == (cash or {}).get("source")
    same_equity_source = (income or {}).get("source") == (balance or {}).get("source")
    ocf_to_ni = (ocf / net_profit) if (ocf is not None and net_profit is not None and net_profit > 0 and same_period and same_cash_source) else None
    op_margin = _pct(op_profit, rev) if rev is not None and rev > 0 else None
    debt_ratio = _pct(debt, assets) if assets is not None and assets > 0 else None
    roe = _pct(net_profit, equity) if (equity is not None and equity > 0 and same_period and same_equity_source) else None

    cash_grade = ("不可比（缺同源同期数据或归母利润非正）" if ocf_to_ni is None else
                  "经营现金流覆盖归母利润" if ocf_to_ni >= 1 else "经营现金流低于归母利润")

    return {
        "period_end": period_end or (bal_row or cf_row or {}).get("period_end"),
        "period_aligned": bool(same_period and inc_row and bal_row and cf_row and same_cash_source and same_equity_source),
        "operating_income_yi": _fmt(rev / Decimal("100000000")) if rev is not None else None,
        "parent_net_profit_yi": _fmt(net_profit / Decimal("100000000")) if net_profit is not None else None,
        "operating_cash_flow_yi": _fmt(ocf / Decimal("100000000")) if ocf is not None else None,
        "ocf_to_net_profit": _fmt(ocf_to_ni),
        "cash_conversion_grade": cash_grade,
        "operating_margin_pct": _fmt(op_margin),
        "debt_to_assets_pct": _fmt(debt_ratio),
        "roe_period_pct": _fmt(roe),
        "note": "经营现金流为合并口径，分母为归母净利润。roe_period_pct 为归母利润/期末总权益，非标准 ROE。金融业不据此评级。",
    }


def compute_technical_risk(daily: dict | None) -> dict | None:
    """Compute moving averages, annualized volatility, drawdown, range, and volume ratio."""
    rows = (daily or {}).get("items") or []
    valid = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        c, h, lo, v = _d(r.get("close")), _d(r.get("high")), _d(r.get("low")), _d(r.get("volume"))
        day = r.get("trading_date")
        if c is not None and c > 0 and h is not None and lo is not None and isinstance(day, str):
            valid.append((day, c, h, lo, v))
    if len(valid) < 5:
        return None

    closes = [x[1] for x in valid]
    highs = [x[2] for x in valid]
    lows = [x[3] for x in valid]
    last_day, last_close = valid[-1][0], valid[-1][1]
    first_close = closes[0]
    period_ret = _pct(last_close - first_close, first_close)

    ma5 = sum(closes[-5:], Decimal("0")) / Decimal("5")
    ma20 = (sum(closes[-20:], Decimal("0")) / Decimal("20")) if len(closes) >= 20 else None

    if ma20 is not None:
        if last_close > ma5 > ma20:
            trend = "短期多头排列（收盘 > MA5 > MA20）"
        elif last_close < ma5 < ma20:
            trend = "短期空头排列（收盘 < MA5 < MA20）"
        else:
            trend = "均线交织/震荡整理"
    else:
        trend = "样本不足 20 日，仅作区间观察"

    # Max drawdown (peak-to-trough on close series)
    peak = closes[0]
    max_dd = Decimal("0")
    for c in closes:
        if c > peak:
            peak = c
        dd = _pct(peak - c, peak) or Decimal("0")
        if dd > max_dd:
            max_dd = dd

    # Annualized volatility from simple daily returns
    rets = [float((b - a) / a) for a, b in zip(closes, closes[1:]) if a > 0]
    ann_vol = None
    if len(rets) >= 5:
        mean = sum(rets) / len(rets)
        var = sum((x - mean) ** 2 for x in rets) / (len(rets) - 1)
        ann_vol = _fmt(Decimal(str(math.sqrt(var) * math.sqrt(252) * 100)))

    # Volume ratio (latest / 20d average)
    vols = [x[4] for x in valid[-21:]]
    vol_ratio_20 = None
    if len(vols) == 21 and all(v is not None and v > 0 for v in vols):
        baseline = vols[:-1]
        avg = sum(baseline, Decimal("0")) / Decimal(len(baseline))
        if avg > 0:
            vol_ratio_20 = _fmt(vols[-1] / avg)

    return {
        "window_bars": len(valid),
        "start_date": valid[0][0],
        "end_date": last_day,
        "last_close_cny": _fmt(last_close),
        "period_return_pct": _fmt(period_ret),
        "ma5_cny": _fmt(ma5),
        "ma20_cny": _fmt(ma20),
        "trend_state": trend,
        "window_high_cny": _fmt(max(highs)),
        "window_low_cny": _fmt(min(lows)),
        "max_drawdown_pct": _fmt(max_dd),
        "annualized_volatility_pct": ann_vol,
        "volume_ratio_vs_20d": vol_ratio_20,
    }


def compute_dividend_and_flow(dividend: dict | None, money_flow: dict | None,
                              price: Decimal | None) -> dict | None:
    """Summarize latest dividend yield estimate and 5-day main money flow."""
    out: dict = {}
    div_items = (dividend or {}).get("items") or []
    if div_items and isinstance(div_items[0], dict):
        latest = div_items[0]
        cash10 = _d(latest.get("cash_per_10_shares_cny"))
        est_yield = None
        if cash10 is not None and cash10 > 0 and price is not None and price > 0:
            est_yield = _fmt(_pct(cash10 / Decimal("10"), price))
        out["dividend"] = {
            "latest_report_date": latest.get("report_date"),
            "latest_ex_date": latest.get("ex_dividend_date"),
            "cash_per_10_shares_cny": _fmt(cash10),
            "single_plan_pretax_yield_pct": est_yield,
            "plan": latest.get("plan"),
        }

    flow_items = (money_flow or {}).get("items") or []
    if flow_items:
        total_main = Decimal("0")
        inflow_days = 0
        count = 0
        for row in flow_items[-5:]:
            v = _d((row or {}).get("main_net_cny"))
            if v is not None:
                total_main += v
                count += 1
                if v > 0:
                    inflow_days += 1
        if count:
            out["money_flow_5d"] = {
                "days": count,
                "main_net_total_wan_cny": _fmt(total_main / Decimal("10000")),
                "inflow_days": inflow_days,
                "direction": "净流入" if total_main > 0 else ("净流出" if total_main < 0 else "持平"),
                "basis_note": "东财大/超大单估算口径，不代表真实机构持仓。",
            }
    return out or None


def build_falsification_triggers(val: dict | None, fin: dict | None,
                                 tech: dict | None, events: dict | None) -> list[dict]:
    """Generate concrete, auditable thesis invalidation thresholds."""
    triggers = []
    if tech and tech.get("window_low_cny"):
        triggers.append({
            "dimension": "技术/风控",
            "condition": f"若收盘价有效跌破近期区间低点 {tech['window_low_cny']} CNY",
            "meaning": "复查除权及波动，不能单凭价格证伪经营判断。",
        })
    if tech and tech.get("annualized_volatility_pct"):
        v = _d(tech["annualized_volatility_pct"])
        if v is not None:
            triggers.append({
                "dimension": "波动风险",
                "condition": f"当前样本年化波动率 {tech['annualized_volatility_pct']}%；若进一步突破 {_fmt(v * Decimal('1.3'))}%",
                "meaning": "波动超过示例阈值，需复核不确定性和原假设。",
            })
    if fin and fin.get("ocf_to_net_profit"):
        triggers.append({
            "dimension": "财报质量",
            "condition": f"示例观察线，下一年度经营现金流/归母利润（当前 {fin['ocf_to_net_profit']}）若跌破 0.60 或由正转负",
            "meaning": "盈利现金转化转弱，需排查应收账款与非经常损益。",
        })
    if val and val.get("methods"):
        first = val["methods"][0]
        bear = first["scenarios"][0]
        bull = first["scenarios"][2]
        triggers.append({
            "dimension": "估值弹性",
            "condition": f"若现价跌破保守情景 {bear['implied_value_cny']} CNY 或高于乐观情景 {bull['implied_value_cny']} CNY",
            "meaning": f"脱离当前 {first['metric']} ±15% 敏感性区间，须核查基本面是否发生结构性变化。",
        })
    unlocks = (events or {}).get("unlocks") or []
    if unlocks:
        u = unlocks[0]
        triggers.append({
            "dimension": "供给冲击",
            "condition": f"关注 {u.get('unlock_date') or '近期'} 限售解禁（{u.get('share_type') or '限售股'}）",
            "meaning": "解禁前后可能引发阶段性筹码供给与换手率跳升。",
        })
    return triggers


def cross_check_quotes(primary: dict | None, secondary: dict | None) -> dict | None:
    """Compare two independent quote vendors to expose price/unit discrepancies."""
    if not primary or not secondary:
        return None
    p1 = _d(primary.get("last_price"))
    p2 = _d(secondary.get("last_price"))
    if p1 is None or p2 is None or p2 <= 0:
        return None
    diff_pct = abs(_pct(p1 - p2, p2) or Decimal("0"))
    return {
        "primary_source": primary.get("source"),
        "primary_price": _fmt(p1),
        "secondary_source": secondary.get("source"),
        "secondary_price": _fmt(p2),
        "diff_pct": _fmt(diff_pct, "0.001"),
        "verified": diff_pct <= Decimal("0.5"),
        "note": ("双源报价一致（偏差 ≤ 0.5%）" if diff_pct <= Decimal("0.5")
                 else "双源报价存在明显偏差，请核查交易时段或复权口径"),
    }


def build_analyst_pack(*, symbol: str, raw_records: dict[str, dict],
                       cross_check: dict | None = None) -> dict:
    """Assemble the complete deterministic analyst computation pack."""
    quote = raw_records.get("a_quote")
    valuation = raw_records.get("a_valuation")
    daily = raw_records.get("a_daily")
    income = raw_records.get("a_income")
    balance = raw_records.get("a_balance")
    cash = raw_records.get("a_cash")
    dividend = raw_records.get("a_dividend")
    money_flow = raw_records.get("a_money_flow")
    events = raw_records.get("a_events")

    price = _d((valuation or {}).get("last_price")) or _d((quote or {}).get("last_price"))
    val_pack = compute_valuation_scenarios(valuation, quote)
    fin_pack = compute_financial_quality(income, balance, cash)
    tech_pack = compute_technical_risk(daily)
    df_pack = compute_dividend_and_flow(dividend, money_flow, price)
    triggers = build_falsification_triggers(val_pack, fin_pack, tech_pack, events)

    coverage_dims = [
        name for name, ok in (
            ("行情报价", quote is not None),
            ("估值指标", valuation is not None),
            ("日线技术", daily is not None),
            ("财务三表", bool(fin_pack and fin_pack["period_aligned"])),
            ("主力资金", money_flow is not None),
            ("分红回报", dividend is not None),
            ("公告索引", raw_records.get("a_notices") is not None),
            ("事件风险", events is not None),
            ("行业板块", raw_records.get("a_sectors") is not None),
            ("双源核验", bool(cross_check and cross_check.get("verified"))),
        ) if ok
    ]
    return {
        "symbol": symbol,
        "valuation_scenarios": val_pack,
        "financial_quality": fin_pack,
        "technical_risk": tech_pack,
        "dividend_and_flow": df_pack,
        "cross_check": cross_check,
        "falsification_triggers": triggers,
        "coverage_dims": coverage_dims,
        "coverage_score": f"{len(coverage_dims)}/10",
    }
