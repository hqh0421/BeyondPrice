"""Offline, deterministic three-year research scenarios in original currency units.

Only explicitly supplied history and scenario assumptions participate in calculations.
Enter ratios as fractions. Positive capex and debt are outflow and liability
magnitudes. Equity and net income are attributable to common shareholders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
import re


D = Decimal
ZERO = D(0)
ONE = D(1)
CENT = D("0.01")
MAX_INPUT = D("1e22")
MIN_INPUT = D("1e-12")
MAX_YEARS = 12
MAX_PEERS = 40
VERSION = "research-model-v1"
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,2})?")
_SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,31}")
SCENARIOS = {"bear": "保守", "base": "中性", "bull": "乐观"}
INDUSTRIES = {
    "manufacturing": "制造",
    "consumer": "消费",
    "bank": "银行",
    "semiconductor": "半导体",
    "software": "订阅软件",
    "resources": "资源",
}


@dataclass(frozen=True)
class Input:
    key: str
    label: str
    unit: str
    min: str
    max: str
    required_for: str
    values: tuple[str, str, str]

    def schema(self) -> dict:
        return {
            "key": self.key, "label": self.label, "unit": self.unit,
            "min": self.min, "max": self.max, "required_for": self.required_for,
            "examples": dict(zip(SCENARIOS, self.values)),
        }


def _rate(key, label, examples, low="0", high="1", for_="forecast"):
    return Input(key, label, "ratio", low, high, for_, tuple(examples.split()))


def _amount(key, label, examples, low="0", unit="currency", for_="forecast"):
    return Input(key, label, unit, low, "10000000000000000000000", for_, tuple(examples.split()))


DRIVERS = {
    "manufacturing": (
        _rate("volume_growth", "销量增速", "-0.03 0.08 0.15", "-0.95", "3"),
        _rate("price_growth", "实现单价增速", "-0.04 -0.01 0.02", "-0.95", "5"),
        _rate("materials_cost_ratio", "材料成本率", "0.55 0.51 0.49"),
        _rate("conversion_cost_ratio", "转换制造成本率", "0.19 0.17 0.16"),
        _rate("opex_ratio", "营业费用率", "0.15 0.14 0.13"),
    ),
    "consumer": (
        _rate("volume_growth", "渠道总销量增速", "-0.04 0.05 0.10", "-0.95", "3"),
        _rate("direct_price_growth", "直营单价增速", "-0.04 0.02 0.04", "-0.95", "5"),
        _rate("wholesale_price_growth", "批发单价增速", "-0.05 0.01 0.03", "-0.95", "5"),
        _rate("direct_mix", "直营销量占比", "0.30 0.35 0.40"),
        _rate("cogs_ratio", "销售成本率", "0.44 0.41 0.39"),
        _rate("distribution_cost_ratio", "渠道支出率", "0.17 0.15 0.14"),
        _rate("opex_ratio", "其他营业费用率", "0.21 0.20 0.19"),
    ),
    "bank": (
        _rate("asset_growth", "生息资产增速", "0.02 0.06 0.09", "-0.95", "2"),
        _rate("net_interest_margin", "净息差", "0.015 0.019 0.022", "-0.20", "0.20"),
        _rate("fee_income_ratio", "非息收入占平均生息资产", "0.004 0.006 0.007", "0", "0.30"),
        _rate("operating_cost_ratio", "成本收入比", "0.42 0.35 0.32"),
        _rate("credit_cost", "信用成本占平均生息资产", "0.008 0.005 0.004", "0", "0.30"),
        _rate("rwa_density", "风险加权资产占期末生息资产", "0.70 0.66 0.63", "0.01", "3", "capital"),
        _rate("cet1_floor", "核心一级资本率情景约束", "0.105 0.105 0.105", "0.01", "1", "capital"),
        _rate("payout_ratio", "净利润分红目标比例", "0.25 0.35 0.40", "0", "1", "capital"),
    ),
    "semiconductor": (
        _rate("shipment_growth", "出货量增速", "-0.05 0.14 0.25", "-0.95", "5"),
        _rate("asp_growth", "平均销售单价增速", "-0.08 0.03 0.07", "-0.95", "5"),
        _rate("gross_margin", "毛利率", "0.42 0.51 0.57", "-1", "1"),
        _rate("rd_ratio", "研发费用率", "0.22 0.21 0.19"),
        _rate("other_opex_ratio", "其他营业费用率", "0.14 0.13 0.12"),
    ),
    "software": (
        _rate("net_retention", "存量净收入留存率", "0.93 1.06 1.15", "0", "3"),
        _rate("new_arr_ratio", "新增 ARR 占期初 ARR", "0.09 0.13 0.18", "0", "3"),
        _rate("non_subscription_ratio", "非订阅收入占订阅收入", "0.08 0.10 0.12"),
        _rate("gross_margin", "毛利率", "0.64 0.72 0.77", "-1", "1"),
        _rate("sales_ratio", "销售费用率", "0.31 0.28 0.26"),
        _rate("rd_ratio", "研发费用率", "0.23 0.21 0.19"),
        _rate("other_opex_ratio", "其他营业费用率", "0.11 0.10 0.09"),
    ),
    "resources": (
        _rate("production_growth", "可售产量增速", "-0.03 0.02 0.06", "-0.95", "3"),
        _rate("price_growth", "实现价格增速", "-0.06 0.01 0.04", "-0.95", "5"),
        _amount("cash_unit_cost", "单位现金生产成本", "45 40 37", unit="currency_per_unit"),
        _rate("royalty_rate", "权益金占收入", "0.07 0.06 0.055"),
        _rate("opex_ratio", "其他营业费用率", "0.14 0.12 0.11"),
        _amount("closure_cost", "储量耗尽时支付的关闭成本", "40000000 35000000 30000000", for_="absolute"),
    ),
}
ANCHORS = {
    "manufacturing": ("output_volume", "selling_price"),
    "consumer": ("channel_volume", "direct_price", "wholesale_price"),
    "bank": ("earning_assets",),
    "semiconductor": ("shipments", "asp"),
    "software": ("arr",),
    "resources": ("production", "realized_price", "reserves"),
}
INDUSTRY_FORMULAS = {
    "manufacturing": "营业利润 = 销量 × 实现单价 ×（1 − 材料成本率 − 转换制造成本率 − 营业费用率）",
    "consumer": "收入 = 渠道总销量 ×［直营占比 × 直营单价 +（1 − 直营占比）× 批发单价］",
    "bank": "净息收入 = 平均生息资产 × 净息差；信用减值 = 平均生息资产 × 信用成本",
    "semiconductor": "营业利润 = 出货量 × 平均销售单价 ×（毛利率 − 研发费用率 − 其他营业费用率）",
    "software": "期末 ARR = 期初 ARR ×（净留存率 + 新增 ARR 比例）；订阅收入按期初与期末 ARR 均值近似",
    "resources": "收入 = 可售产量 × 实现价；营业利润扣现金生产成本、权益金、其他营业费用及折旧摊销",
}
EARNINGS = (
    _rate("tax_rate", "所得税率（无亏损抵税）", "0.25 0.25 0.25", "0", "0.70", "earnings"),
    _rate("share_growth", "股份数年增速", "0.02 0.01 0.005", "-0.50", "1", "eps"),
)
INDUSTRIAL = (
    _amount("net_interest_expense", "年净利息支出（收入填负数）", "40000000 35000000 30000000",
            low="-10000000000000000000000", for_="earnings"),
    _rate("da_ratio", "折旧摊销占收入", "0.035 0.04 0.045", "0", "1", "cash_flow"),
    _rate("capex_ratio", "资本开支占收入", "0.08 0.07 0.075", "0", "2", "cash_flow"),
    _rate("nwc_ratio", "期末经营营运资本占收入", "0.19 0.15 0.13", "-1", "2", "cash_flow"),
)
COST_OF_EQUITY = (
    _rate("risk_free_rate", "无风险利率", "0.035 0.03 0.025", "-0.02", "0.25", "absolute"),
    _rate("equity_risk_premium", "股权风险溢价", "0.065 0.055 0.05", "0", "0.50", "absolute"),
    _rate("beta", "股权贝塔", "1.25 1.10 1.0", "0", "5", "absolute"),
)
COST_OF_DEBT = (
    _rate("cost_of_debt", "税前债务成本", "0.06 0.05 0.045", "0", "0.50", "absolute"),
    _rate("debt_weight", "目标债务占资本权重", "0.25 0.25 0.25", "0", "0.95", "absolute"),
)
GROWTH = _rate("terminal_growth", "永续增速", "0.01 0.025 0.03", "0", "0.15", "absolute")
TERMINAL_ROIC = _rate("terminal_roic", "终值期投入资本回报率", "0.11 0.16 0.21", "0.001", "1", "absolute")
TERMINAL_ROE = _rate("terminal_roe", "终值期权益回报率", "0.085 0.115 0.14", "0.001", "1", "absolute")

BRIDGE = ("cash", "debt", "minority_interest", "preferred_equity", "non_operating_assets")
BASE_HISTORY = (
    "revenue", "gross_profit", "op_profit", "net_income", "ocf", "capex", "equity", "shares",
    "nwc", "da", "assets", "liabilities", "total_equity", "opening_cash", "closing_cash",
    "cash_from_investing", "cash_from_financing", "cash_fx", "normalized_net_income",
) + BRIDGE
HISTORY_FIELDS = set(BASE_HISTORY).union(
    *ANCHORS.values(), ("risk_weighted_assets", "cet1_capital", "direct_mix")
)
NONNEGATIVE_HISTORY = set(BRIDGE).union(
    *ANCHORS.values(), ("revenue", "capex", "shares", "da", "assets", "liabilities",
                       "opening_cash", "closing_cash", "risk_weighted_assets", "direct_mix"),
) - {"cet1_capital"}


def _schema(industry):
    if industry == "bank":
        return DRIVERS[industry] + EARNINGS + COST_OF_EQUITY + (GROWTH, TERMINAL_ROE)
    terminal = () if industry == "resources" else (GROWTH, TERMINAL_ROIC)
    return DRIVERS[industry] + EARNINGS + INDUSTRIAL + COST_OF_EQUITY + COST_OF_DEBT + terminal


def _mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} 必须是对象")
    return value


def _array(value, name, max_length):
    if not isinstance(value, list) or len(value) > max_length:
        raise ValueError(f"{name} 必须为最多 {max_length} 项的数组")
    return value


def _decimal(raw, name, low=-MAX_INPUT, high=MAX_INPUT):
    if raw is None or raw == "":
        return None
    if type(raw) not in (str, int):
        raise ValueError(f"{name} 必须是十进制字符串或整数")
    try:
        value = str(raw).strip()
        if len(value) > 60 or not _NUMBER.fullmatch(value):
            raise ValueError(f"{name} 必须是有限十进制数")
        number = D(value)
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError(f"{name} 必须是有限十进制数") from exc
    if not low <= number <= high or (number and abs(number) < MIN_INPUT):
        raise ValueError(f"{name} 超出允许范围")
    return number


def _positive(raw, name):
    number = _decimal(raw, name, ZERO)
    if number == 0:
        raise ValueError(f"{name} 必须大于零")
    return number


def _date(raw, name):
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
        raise ValueError(f"{name} 必须使用 YYYY-MM-DD")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 日期无效") from exc


def _symbol(raw, name):
    if not isinstance(raw, str) or not _SYMBOL.fullmatch(raw):
        raise ValueError(f"{name} 无效")
    return raw.upper()


def _industry(raw):
    if not isinstance(raw, str) or raw not in INDUSTRIES:
        raise ValueError("industry 无效")
    return raw


def _year(raw, name):
    if type(raw) is not int or not 1900 <= raw <= 2197:
        raise ValueError(f"{name} 必须为 1900 至 2197 的整数")
    return raw


def _history(raw, currency, as_of):
    rows = {}
    for index, item in enumerate(_array(raw, "history", MAX_YEARS)):
        name = f"history[{index}]"
        row = _mapping(item, name)
        year = _year(row.get("year"), f"{name}.year")
        if year in rows:
            raise ValueError(f"财年 {year} 重复")
        if row.get("currency", currency) != currency:
            raise ValueError(f"{name} 币种与报告不一致")
        if row.get("period_type", "FY") != "FY":
            raise ValueError(f"{name} 只接受年度数据")
        ended = _date(row.get("period_end"), f"{name}.period_end")
        disclosed = _date(row.get("disclosed_date"), f"{name}.disclosed_date")
        if ended and abs(ended.year - year) > 1:
            raise ValueError(f"{name} 的 period_end 与财年不一致")
        if disclosed and ((ended and disclosed < ended) or (not ended and disclosed.year < year)):
            raise ValueError(f"{name} 的披露日早于报告期")
        if as_of and (not disclosed or disclosed > as_of):
            raise ValueError(f"{name} 缺少可用披露日期或晚于取数截止")
        evidence = _array(row.get("evidence_ids", []), f"{name}.evidence_ids", 30)
        if any(not isinstance(v, str) or not v or len(v) > 128 for v in evidence):
            raise ValueError(f"{name}.evidence_ids 无效")
        values = {}
        for key in sorted(HISTORY_FIELDS & row.keys()):
            low = ZERO if key in NONNEGATIVE_HISTORY else -MAX_INPUT
            high = ONE if key == "direct_mix" else MAX_INPUT
            values[key] = _decimal(row[key], f"{name}.{key}", low, high)
        if values.get("shares") == 0:
            raise ValueError(f"{name}.shares 必须大于零")
        rows[year] = {
            "year": year, "period_end": ended, "disclosed_date": disclosed,
            "evidence_ids": list(dict.fromkeys(evidence)), **values,
        }
    ordered = [rows[year] for year in sorted(rows)]
    ends = [row['period_end'] for row in ordered if row['period_end'] is not None]
    if any(later <= earlier for earlier, later in zip(ends, ends[1:])):
        raise ValueError("\u5386\u53f2\u8d22\u5e74\u671f\u672b\u65e5\u671f\u5fc5\u987b\u4e25\u683c\u9012\u589e")
    return ordered


def _assumptions(raw, specs):
    raw = _mapping(raw, "assumptions")
    if raw.keys() & SCENARIOS.keys():
        if raw.keys() - SCENARIOS.keys():
            raise ValueError("assumptions 不可混用情景对象与平铺字段")
    else:
        raw = {"base": raw}
    fields = {spec.key: spec for spec in specs}
    result = {}
    for scenario in SCENARIOS:
        group = _mapping(raw.get(scenario, {}), f"assumptions.{scenario}")
        invalid = sorted(group.keys() - fields.keys())
        if invalid:
            raise ValueError(f"assumptions.{scenario} 包含未知或跨行业字段 {invalid[0]}")
        result[scenario] = {}
        for key, raw_value in group.items():
            field = fields[key]
            value = _decimal(raw_value, f"assumptions.{scenario}.{key}", D(field.min), D(field.max))
            if value is not None:
                result[scenario][key] = value
    return result


def _missing(values, fields, prefix):
    return [f"{prefix}.{key}" for key in fields if values.get(key) is None]


def _nonnegative_profit_after_tax(profit, tax):
    if profit >= ZERO:
        return profit * (ONE - tax)
    return profit


def _grow(previous, key, rate):
    return previous[key] * (ONE + rate)


def _operations(industry, previous, a):
    if industry == "manufacturing":
        volume = _grow(previous, "output_volume", a["volume_growth"])
        price = _grow(previous, "selling_price", a["price_growth"])
        revenue = volume * price
        gross = revenue * (ONE - a["materials_cost_ratio"] - a["conversion_cost_ratio"])
        result = {"output_volume": volume, "selling_price": price}
        op_profit = gross - revenue * a["opex_ratio"]
    elif industry == "consumer":
        volume = _grow(previous, "channel_volume", a["volume_growth"])
        direct = _grow(previous, "direct_price", a["direct_price_growth"])
        wholesale = _grow(previous, "wholesale_price", a["wholesale_price_growth"])
        direct_revenue = volume * a["direct_mix"] * direct
        wholesale_revenue = volume * (ONE - a["direct_mix"]) * wholesale
        revenue = direct_revenue + wholesale_revenue
        gross = revenue * (ONE - a["cogs_ratio"])
        result = {"channel_volume": volume, "direct_price": direct, "wholesale_price": wholesale,
                  "direct_revenue": direct_revenue, "wholesale_revenue": wholesale_revenue}
        op_profit = gross - revenue * (a["distribution_cost_ratio"] + a["opex_ratio"])
    elif industry == "bank":
        assets = _grow(previous, "earning_assets", a["asset_growth"])
        average = (previous["earning_assets"] + assets) / 2
        interest = average * a["net_interest_margin"]
        fee = average * a["fee_income_ratio"]
        revenue = interest + fee
        gross = None
        # A cost-to-income ratio cannot model expenses with nonpositive income.
        if revenue <= ZERO:
            return None
        pre_provision = revenue * (ONE - a["operating_cost_ratio"])
        provision = average * a["credit_cost"]
        result = {"earning_assets": assets, "net_interest_income": interest, "fee_income": fee,
                  "pre_provision_profit": pre_provision, "credit_provision": provision}
        op_profit = pre_provision - provision
    elif industry == "semiconductor":
        shipments = _grow(previous, "shipments", a["shipment_growth"])
        asp = _grow(previous, "asp", a["asp_growth"])
        revenue = shipments * asp
        gross = revenue * a["gross_margin"]
        result = {"shipments": shipments, "asp": asp, "rd_expense": revenue * a["rd_ratio"]}
        op_profit = gross - result["rd_expense"] - revenue * a["other_opex_ratio"]
    elif industry == "software":
        opening = previous["arr"]
        arr = opening * (a["net_retention"] + a["new_arr_ratio"])
        recurring = (opening + arr) / 2
        revenue = recurring * (ONE + a["non_subscription_ratio"])
        gross = revenue * a["gross_margin"]
        result = {"arr": arr, "subscription_revenue": recurring,
                  "new_arr": opening * a["new_arr_ratio"]}
        op_profit = gross - revenue * (a["sales_ratio"] + a["rd_ratio"] + a["other_opex_ratio"])
    else:
        production = _grow(previous, "production", a["production_growth"])
        price = _grow(previous, "realized_price", a["price_growth"])
        reserves = previous["reserves"] - production
        if reserves < ZERO:
            return None
        revenue = production * price
        gross = revenue * (ONE - a["royalty_rate"] - a["da_ratio"]) - production * a["cash_unit_cost"]
        result = {"production": production, "realized_price": price, "reserves": reserves}
        op_profit = gross - revenue * a["opex_ratio"]
    return {**result, "revenue": revenue, "gross_profit": gross, "op_profit": op_profit}


def _cash_flow(year, previous, a):
    year["nopat"] = _nonnegative_profit_after_tax(year["op_profit"], a["tax_rate"])
    year["da"] = year["revenue"] * a["da_ratio"]
    year["capex"] = year["revenue"] * a["capex_ratio"]
    year["nwc"] = year["revenue"] * a["nwc_ratio"]
    year["delta_nwc"] = year["nwc"] - previous["nwc"]
    year["fcff"] = year["nopat"] + year["da"] - year["capex"] - year["delta_nwc"]


def _bank_capital(year, previous, a):
    rwa = year["earning_assets"] * a["rwa_density"]
    book = previous["equity"]
    pretax_cet1 = previous["cet1_capital"] + year["net_income"]
    floor = a["cet1_floor"] * rwa
    planned_dividend = max(ZERO, year["net_income"]) * a["payout_ratio"]
    dividend = min(planned_dividend, max(ZERO, pretax_cet1 - floor))
    cet1 = pretax_cet1 - dividend
    year.update(
        risk_weighted_assets=rwa, cet1_capital=cet1, cet1_ratio=cet1 / rwa,
        capital_shortfall=max(ZERO, floor - cet1), dividends=dividend,
        equity=book + year["net_income"] - dividend,
        roe=year["net_income"] / book if book > ZERO else None,
    )


def _forecast(industry, scenario, last, a, synthetic):
    missing = _missing(last, ANCHORS[industry], "history")
    driver_keys = [spec.key for spec in DRIVERS[industry] if spec.required_for == "forecast"]
    if industry == "resources":
        driver_keys.append("da_ratio")
    missing.extend(_missing(a, driver_keys, "assumptions"))
    result = {
        "id": scenario, "label": SCENARIOS[scenario], "status": "blocked", "missing": missing,
        "years": [], "drivers": a, "reason": None, "formula": INDUSTRY_FORMULAS[industry],
        "origin": "synthetic_example" if synthetic else "user_scenario",
    }
    if not last:
        missing.insert(0, "history.year")
    invalid_anchors = [key for key in ANCHORS[industry] if key in last and last[key] is not None and last[key] <= ZERO]
    if invalid_anchors:
        result["reason"] = "行业驱动的历史起点必须大于零"
        missing.extend(f"history.{key}" for key in invalid_anchors)
    if missing:
        return result

    profit_keys = ("tax_rate",) if industry == "bank" else ("tax_rate", "net_interest_expense")
    profit_missing = _missing(a, profit_keys, "assumptions")
    shares_missing = _missing(last, ("shares",), "history") + _missing(a, ("share_growth",), "assumptions")
    if industry == "bank":
        capital_missing = _missing(last, ("equity", "cet1_capital", "risk_weighted_assets"), "history")
        capital_missing += _missing(a, ("rwa_density", "cet1_floor", "payout_ratio"), "assumptions")
        if last.get("risk_weighted_assets") == ZERO:
            capital_missing.append("history.risk_weighted_assets")
        if last.get("equity") is not None and last["equity"] <= ZERO:
            capital_missing.append("history.equity")
    else:
        capital_missing = _missing(last, ("nwc",), "history")
        capital_missing += _missing(a, ("tax_rate", "da_ratio", "capex_ratio", "nwc_ratio"), "assumptions")

    previous = last
    years = []
    for offset in range(1, 4):
        year = _operations(industry, previous, a)
        if year is None:
            result["reason"] = {"bank": "\u51c0\u6536\u5165\u975e\u6b63\u65f6\u6210\u672c\u6536\u5165\u6bd4\u6a21\u578b\u65e0\u6548"}.get(industry, "\u8d44\u6e90\u9500\u552e\u91cf\u8d85\u8fc7\u53ef\u5f00\u91c7\u50a8\u91cf")
            return result
        year.update(year=last["year"] + offset, net_income=None, shares=None, eps=None, fcff=None, equity=None)
        if not profit_missing:
            pretax = year["op_profit"] if industry == "bank" else year["op_profit"] - a["net_interest_expense"]
            year["net_income"] = _nonnegative_profit_after_tax(pretax, a["tax_rate"])
        if not shares_missing:
            year["shares"] = _grow(previous, "shares", a["share_growth"])
            if year["net_income"] is not None:
                year["eps"] = year["net_income"] / year["shares"]
        if industry == "bank" and not profit_missing and not capital_missing:
            _bank_capital(year, previous, a)
        if industry != "bank" and not capital_missing:
            _cash_flow(year, previous, a)
        years.append(year)
        previous = year
    missing.extend(dict.fromkeys(profit_missing + shares_missing + capital_missing))
    result.update(status="partial" if missing else "ready", years=years)
    return result



def _method(industry):
    return {"bank": "residual_income", "resources": "reserve_dcf"}.get(industry, "fcff_dcf")


def _blocked(method, missing=(), reason=None):
    return {"status": "blocked", "method": method, "missing": list(missing),
            "reason": reason, "enterprise_value": None, "equity_value": None,
            "per_share": None, "discount_rate": None, "terminal_share": None, "bridge": None}


def _discount_rate(industry, a):
    specs = COST_OF_EQUITY if industry == "bank" else COST_OF_EQUITY + COST_OF_DEBT
    required = [spec.key for spec in specs]
    if industry != "bank":
        required.append("tax_rate")
    missing = _missing(a, required, "assumptions")
    if missing:
        return None, missing
    ke = a["risk_free_rate"] + a["beta"] * a["equity_risk_premium"]
    if industry == "bank":
        return ke, []
    debt = a["debt_weight"]
    return ke * (ONE - debt) + a["cost_of_debt"] * (ONE - a["tax_rate"]) * debt, []


def _present_value(cash_flows, rate):
    return sum(flow / ((ONE + rate) ** year) for year, flow in enumerate(cash_flows, 1))


def _bridge(last, ev):
    missing = _missing(last, BRIDGE, "history")
    result = {
        "enterprise_value": ev, "cash": last.get("cash"), "debt": last.get("debt"),
        "minority_interest": last.get("minority_interest"),
        "preferred_equity": last.get("preferred_equity"),
        "non_operating_assets": last.get("non_operating_assets"), "equity_value": None,
    }
    if not missing:
        result["equity_value"] = (ev + last["cash"] + last["non_operating_assets"] - last["debt"]
                                  - last["minority_interest"] - last["preferred_equity"])
    return result, missing


def _reserve_terminal(year, rate, closure_cost, cash_factor):
    years = year["reserves"] / year["production"]
    if years > 100:
        return None
    whole = int(years)
    partial = years - whole
    # In steady state operating working capital is unchanged until closure.
    steadied = year["fcff"] + year["delta_nwc"]
    discounted_unit_stream = sum(ONE / (ONE + rate) ** i for i in range(1, whole + 1))
    if partial:
        discounted_unit_stream += partial / (ONE + rate) ** years
    close = (year["nwc"] - closure_cost) / (ONE + rate) ** years
    return {
        "value": steadied * cash_factor * discounted_unit_stream + close,
        "life": years + 3,
        "discounted_unit_stream": discounted_unit_stream,
        "closure_present_value_y3": close,
        "steady_fcff": steadied,
    }


def _absolute(industry, last, forecast, a, *, rate_override=None, x_override=None):
    method = _method(industry)
    rate, missing = _discount_rate(industry, a)
    years = forecast["years"]
    if not years:
        return _blocked(method, forecast["missing"] + missing,
                        forecast["reason"] or "需要完整的显式期行业驱动")
    y3 = years[-1]
    terminal_specs = {
        "bank": ("terminal_growth", "terminal_roe"),
        "resources": ("closure_cost",),
    }.get(industry, ("terminal_growth", "terminal_roic"))
    missing.extend(_missing(a, terminal_specs, "assumptions"))
    if industry == "bank":
        needed = ("net_income", "equity", "capital_shortfall")
        reason = "缺少银行净利润、普通股权益或 CET1 资本桥"
    else:
        needed = ("nopat", "fcff")
        reason = "缺少显式期 FCFF 所需的税、折旧、资本开支或营运资本"
    if _missing(y3, needed, "forecast"):
        return _blocked(method, list(dict.fromkeys(missing + forecast["missing"])), reason)
    if missing:
        return _blocked(method, missing)
    if rate_override is not None:
        rate = rate_override
    if not ZERO < rate < ONE:
        return _blocked(method, reason="折现率须大于零且小于 100%")

    result = _blocked(method)
    result["discount_rate"] = rate
    offset = (ONE + rate) ** 3
    if industry == "bank":
        g = a["terminal_growth"]
        roe = a["terminal_roe"] if x_override is None else x_override
        if rate - g < D("0.001") or roe <= ZERO or roe < g or roe > ONE:
            return _blocked(method, reason="永续增速须低于权益成本至少 0.1 个百分点，且不得超过终值 ROE")
        if last["cet1_capital"] < a["cet1_floor"] * last["risk_weighted_assets"]:
            return _blocked(method, reason="历史期末 CET1 低于所设约束，未建模资本补充")
        if any(item["equity"] <= ZERO or item["capital_shortfall"] > ZERO for item in years):
            return _blocked(method, reason="普通股权益或预测 CET1 资本约束未满足")
        opening_books = [last["equity"], years[0]["equity"], years[1]["equity"]]
        explicit = [item["net_income"] - rate * book for item, book in zip(years, opening_books)]
        pv_explicit = _present_value(explicit, rate)
        terminal = (roe - rate) * y3["equity"] / (rate - g)
        equity = last["equity"] + pv_explicit + terminal / offset
        result.update(
            equity_value=equity, terminal_growth=g, terminal_roe=roe,
            terminal_reinvestment_rate=g / roe, terminal_payout_ratio=ONE - g / roe,
            pv_explicit=pv_explicit, opening_common_equity=last["equity"],
            formula="普通股权益价值 = 期初普通股账面权益 + 显式期剩余收益现值 + 剩余收益终值现值",
        )
        basis = equity
    else:
        pv_explicit = _present_value([item["fcff"] for item in years], rate)
        if industry == "resources":
            factor = ONE if x_override is None else x_override
            continuation = _reserve_terminal(y3, rate, a["closure_cost"], factor)
            if continuation is None:
                return _blocked(method, reason="储量延续期超过 100 年模型上限")
            terminal = continuation.pop("value")
            result.update(
                continuation, pv_explicit=pv_explicit, steady_fcff_factor=factor,
                formula="EV = 三年显式 FCFF 现值 + 余下可售储量经营现金流与闭矿结算的现值",
            )
        else:
            g = a["terminal_growth"] if x_override is None else x_override
            roic = a["terminal_roic"]
            if g < ZERO or rate - g < D("0.001") or roic < g:
                return _blocked(method, reason="永续增速须低于 WACC 至少 0.1 个百分点，且不得超过终值 ROIC")
            if y3["nopat"] <= ZERO:
                return _blocked(method, reason="显式期末 NOPAT 须为正，当前未建模亏损后的转正路径")
            reinvestment = g / roic
            terminal_fcff = y3["nopat"] * (ONE + g) * (ONE - reinvestment)
            terminal = terminal_fcff / (rate - g)
            result.update(
                terminal_growth=g, terminal_roic=roic, terminal_reinvestment_rate=reinvestment,
                terminal_fcff=terminal_fcff, pv_explicit=pv_explicit,
                formula="EV = 显式 FCFF 现值 + NOPAT₄ ×（1 − 永续增速 ÷ 终值 ROIC）÷（WACC − 永续增速）的现值",
            )
        ev = pv_explicit + terminal / offset
        bridge, bridge_missing = _bridge(last, ev)
        missing.extend(bridge_missing)
        equity = bridge["equity_value"]
        result.update(enterprise_value=ev, equity_value=equity, bridge=bridge)
        basis = ev

    if last.get("shares") is None:
        missing.append("history.shares")
    elif equity is not None:
        result["per_share"] = equity / last["shares"]
    if equity is not None and equity < ZERO:
        result["reason"] = "估算权益余值为负，需要单独评估资本结构和清算假设"
    result.update(
        status="partial" if missing else "ready", missing=missing,
        terminal_value=terminal, pv_terminal=terminal / offset,
        terminal_share=terminal / offset / basis if basis is not None and basis > ZERO else None,
    )
    return result


def _sensitivity(industry, last, base, a, absolute):
    y_key = "discount_rate"
    x_key = {"bank": "terminal_roe", "resources": "steady_fcff_factor"}.get(industry, "terminal_growth")
    result = {"status": "blocked", "y_key": y_key, "x_key": x_key, "y_values": [], "x_values": [],
              "cells": [], "cell_reasons": [], "reason": None}
    if absolute["per_share"] is None:
        result["reason"] = "需要中性情景的权益每股估值"
        return result
    rate = absolute["discount_rate"]
    x = absolute[x_key]
    radius = {"bank": D("0.02"), "resources": D("0.20")}.get(industry, D("0.01"))
    xs = [x - radius, x, x + radius]
    ys = [rate - D("0.01"), rate, rate + D("0.01")]
    cells, reasons = [], []
    for y in ys:
        values = [_absolute(industry, last, base, a, rate_override=y, x_override=xv) for xv in xs]
        cells.append([item["per_share"] for item in values])
        reasons.append([item["reason"] if item["per_share"] is None else None for item in values])
    result.update(status="ready", y_values=ys, x_values=xs, cells=cells, cell_reasons=reasons)
    return result


def _price_basis(last, price_date):
    if not price_date:
        return "需要输入明确的估值日期"
    if not last:
        return "需要输入年度历史财务"
    if not last["disclosed_date"]:
        return "需要最近财务的披露日期以完成时点对齐"
    if price_date < last["disclosed_date"]:
        return "估值日期早于最近财务期的披露日期"
    return None


def _reverse(industry, last, base, absolute, price, price_date):
    method = {"bank": "implied_terminal_roe", "resources": "implied_steady_fcff"}.get(
        industry, "implied_terminal_roic",
    )
    result = {"status": "blocked", "method": method, "reason": None, "metrics": {}}
    reason = _price_basis(last, price_date)
    if reason or price is None or absolute["per_share"] is None:
        result["reason"] = reason or "需要输入可比时点估算值与同币种现价"
        return result
    rate = absolute["discount_rate"]
    offset = (ONE + rate) ** 3
    market_cap = price * last["shares"]
    y3 = base["years"][-1]
    equity_target = {"market_cap": market_cap, "price_date": price_date}
    if industry == "bank":
        g = absolute["terminal_growth"]
        terminal = (market_cap - last["equity"] - absolute["pv_explicit"]) * offset
        implied_roe = rate + terminal * (rate - g) / y3["equity"]
        metrics = {**equity_target, "required_terminal_roe": implied_roe, "terminal_growth": g}
        if not ZERO < implied_roe <= ONE or implied_roe < g:
            result.update(reason="现价要求的终值 ROE 无法支撑所选永续增速或超出模型范围", metrics=metrics)
            return result
        metrics["required_retention_ratio"] = g / implied_roe
    else:
        ev = _bridge(last, ZERO)[0]["equity_value"]
        target_ev = market_cap - ev
        target_terminal = (target_ev - absolute["pv_explicit"]) * offset
        metrics = {**equity_target, "required_enterprise_value": target_ev}
        if industry == "resources":
            unit_pv = absolute["discounted_unit_stream"]
            if unit_pv <= ZERO:
                result.update(reason="三年显式期后没有余下储量，无法反推延续期现金流", metrics=metrics)
                return result
            required_flow = (target_terminal - absolute["closure_present_value_y3"]) / unit_pv
            metrics.update(required_steady_fcff=required_flow, scenario_steady_fcff=absolute["steady_fcff"],
                           remaining_reserve_years=absolute["life"] - 3)
        else:
            g = absolute["terminal_growth"]
            required_flow = target_terminal * (rate - g)
            pre_reinvestment = y3["nopat"] * (ONE + g)
            reinvestment = ONE - required_flow / pre_reinvestment
            metrics.update(required_terminal_fcff=required_flow, required_reinvestment_ratio=reinvestment,
                           terminal_growth=g)
            if g == ZERO or not ZERO < reinvestment <= ONE:
                result.update(reason="固定永续增速下，现价无法反推出模型范围内的唯一正 ROIC", metrics=metrics)
                return result
            roic = g / reinvestment
            if roic > ONE:
                result.update(reason="现价要求的终值 ROIC 超出模型范围", metrics=metrics)
                return result
            metrics["required_terminal_roic"] = roic
    result.update(status="ready", metrics=metrics, timing_basis="unadjusted_fiscal_year_end_scenario_not_current_fair_value")
    return result


def _quantile(values, fraction):
    index = fraction * (len(values) - 1)
    base = int(index)
    return values[base] + (index - base) * (values[min(base + 1, len(values) - 1)] - values[base])


def _relative(industry, last, raw_peers, price_date, currency, symbol, synthetic):
    metric, denominator, numerator, basis = {
        "bank": ("PB", "equity", "market_cap", "reported"),
        "resources": ("PE_NORMALIZED", "normalized_net_income", "market_cap", "normalized"),
        "software": ("EV_REVENUE", "revenue", "enterprise_value", "reported"),
    }.get(industry, ("PE", "net_income", "market_cap", "reported"))
    result = {"status": "blocked", "reason": None, "metric": metric, "peer_count": 0,
              "peers": [], "excluded": [], "multiples": None, "per_share": None}
    rows = _array(raw_peers, "peers", MAX_PEERS)
    reason = _price_basis(last, price_date)
    accepted = []
    seen = set()
    for index, raw in enumerate(rows):
        name = f"peers[{index}]"
        peer = _mapping(raw, name)
        peer_symbol = _symbol(peer.get("symbol"), name)
        peer_industry = _industry(peer.get("industry"))
        peer_date = _date(peer.get("price_date"), f"{name}.price_date")
        disclosed = _date(peer.get("disclosed_date"), f"{name}.disclosed_date")
        peer_year = _year(peer.get("year"), f"{name}.year")
        peer_num = _decimal(peer.get(numerator), f"{name}.{numerator}")
        peer_den = _decimal(peer.get(denominator), f"{name}.{denominator}")
        excluded_reason = None
        if peer_symbol == symbol or peer_symbol in seen:
            excluded_reason = "同标的或重复可比公司"
        elif peer.get("synthetic", False) is not synthetic:
            excluded_reason = "合成和用户输入样本不可混用"
        elif peer_industry != industry or peer.get("currency") != currency:
            excluded_reason = "行业或计价币种不一致"
        elif peer.get("basis") != basis:
            excluded_reason = "财务口径未明确对齐"
        elif reason or peer_year != last["year"] or peer_date != price_date:
            excluded_reason = "财年或估值日期不一致"
        elif not disclosed or disclosed.year < peer_year or disclosed > peer_date:
            excluded_reason = "可比财务披露日期不能支持该时点"
        elif peer_num is None or peer_den is None or peer_num <= ZERO or peer_den <= ZERO:
            excluded_reason = "倍数分子分母须为已披露正值"
        else:
            multiple = peer_num / peer_den
            if not D("0.01") <= multiple <= D(1000):
                excluded_reason = "倍数超出 0.01 至 1000 的检查范围"
        if excluded_reason:
            result["excluded"].append({"symbol": peer_symbol, "reason": excluded_reason})
        else:
            seen.add(peer_symbol)
            accepted.append({"symbol": peer_symbol, "multiple": multiple,
                             numerator: peer_num, denominator: peer_den})
    result.update(peer_count=len(accepted), peers=accepted)

    target = last.get(denominator)
    if reason or target is None or target <= ZERO or len(accepted) < 3:
        result["reason"] = reason or (
            "标的估值分母缺失或不为正" if target is None or target <= ZERO else "至少需要三家合格可比公司"
        )
        return result
    multiples = sorted(peer["multiple"] for peer in accepted)
    quartiles = {"q1": _quantile(multiples, D("0.25")), "median": _quantile(multiples, D("0.5")),
                 "q3": _quantile(multiples, D("0.75"))}
    value = {key: multiple * target for key, multiple in quartiles.items()}
    result.update(status="partial", multiples=quartiles, basis=basis, denominator=denominator,
                  target_denominator=target, valuation_date=price_date, fiscal_year=last["year"])
    if numerator == "enterprise_value":
        result["enterprise_value"] = value
        adjusted = {key: _bridge(last, ev) for key, ev in value.items()}
        if adjusted["median"][1]:
            result["reason"] = "股权桥缺少现金、债务、少数权益、优先股或非经营资产字段"
            return result
        value = {key: pair[0]["equity_value"] for key, pair in adjusted.items()}
    result["equity_value"] = value
    if last.get("shares") is None:
        result["reason"] = "未提供普通股股份数"
        return result
    result.update(status="ready", per_share={key: v / last["shares"] for key, v in value.items()})
    return result


def _ratio(numerator, denominator):
    if numerator is not None and denominator is not None and denominator > ZERO:
        return numerator / denominator
    return None


def _gap(values, fields, signs):
    if any(values.get(key) is None for key in fields):
        return None
    return sum(values[key] * sign for key, sign in zip(fields, signs))


def _issue(code, message, *, year=None, severity="review"):
    result = {"code": code, "message": message, "severity": severity}
    if year is not None:
        result["year"] = year
    return result


def _audit(history, scenarios, valuation, industry, synthetic):
    audit = {"status": "blocked", "history": [], "flags": [], "checks": []}
    previous = {}
    checks = []
    audit["flags"].append(_issue(
        "SYNTHETIC_HISTORY" if synthetic else "HISTORY_NOT_INDEPENDENTLY_VERIFIED",
        "历史与可比样本均为纯合成" if synthetic else "历史与可比样本由调用方提供，请复核原始披露和口径",
        severity="info",
    ))
    for row in history:
        year = row["year"]
        revenue, profit, equity = (row.get(k) for k in ("revenue", "net_income", "equity"))
        latest_equity = previous.get("equity")
        avg_equity = (
            (latest_equity + equity) / 2 if previous.get("year") == year - 1
            and latest_equity is not None and equity is not None and min(latest_equity, equity) > ZERO else None
        )
        metrics = {
            "op_margin": _ratio(row.get("op_profit"), revenue),
            "net_margin": _ratio(profit, revenue),
            "roe": _ratio(profit, avg_equity),
            "eps_on_provided_shares": _ratio(profit, row.get("shares")),
        }
        prior_revenue = previous.get("revenue")
        if previous.get("year") == year - 1 and revenue is not None and prior_revenue and prior_revenue > ZERO:
            metrics["revenue_yoy"] = revenue / prior_revenue - ONE

        flags = []
        if industry == "bank":
            metrics["cet1_ratio"] = _ratio(row.get("cet1_capital"), row.get("risk_weighted_assets"))
        else:
            metrics["gross_margin"] = _ratio(row.get("gross_profit"), revenue)
            metrics["cash_conversion"] = _ratio(row.get("ocf"), profit)
            metrics["cash_after_capex"] = _gap(row, ("ocf", "capex"), (1, -1))
            metrics["net_debt"] = _gap(row, ("debt", "cash"), (1, -1))
            if metrics["cash_conversion"] is not None and metrics["cash_conversion"] < D("0.70"):
                flags.append(_issue("CASH_CONVERSION_REVIEW", "经营现金流低于归母净利润的 70%，复核非现金损益或营运资本", year=year))
        if not row["disclosed_date"]:
            flags.append(_issue("UNDATED_HISTORY", "未提供财务披露日期", year=year))
        if not synthetic and not row["evidence_ids"]:
            flags.append(_issue("UNLINKED_HISTORY", "未附本地证据编号", year=year))
        if previous and previous["year"] != year - 1:
            flags.append(_issue("NONCONSECUTIVE_HISTORY", "财年不连续，本跨期不计算同比或平均期初期末权益", year=year))
        if profit is not None and profit < ZERO:
            flags.append(_issue("NET_LOSS", "当年归母净亏损，正盈利倍数不适用", year=year))
        if equity is not None and equity <= ZERO:
            flags.append(_issue("NONPOSITIVE_EQUITY", "普通股期末账面权益不为正", year=year))
        row_checks = [
            ("balance_sheet", ("assets", "liabilities", "total_equity"), (1, -1, -1)),
            ("cash_rollforward", ("closing_cash", "opening_cash", "ocf", "cash_from_investing",
                                  "cash_from_financing", "cash_fx"), (1, -1, -1, -1, -1, -1)),
        ]
        for key, fields, signs in row_checks:
            residual = _gap(row, fields, signs)
            status = "blocked" if residual is None else ("pass" if abs(residual) <= CENT else "review")
            checks.append({"year": year, "key": key, "status": status, "residual": residual,
                           "missing": _missing(row, fields, "history")})
        if industry == "bank" and row.get("cet1_capital") is not None and row.get("risk_weighted_assets") == ZERO:
            flags.append(_issue("BANK_RWA_ZERO", "风险加权资产为零，核心一级资本率无法评估", year=year))
        audit["history"].append({"year": year, "metrics": metrics, "flags": flags,
                                 "evidence_ids": row["evidence_ids"]})
        previous = row

    for scenario in scenarios:
        if any(y.get("capital_shortfall", ZERO) > ZERO for y in scenario["years"]):
            audit["flags"].append({**_issue("BANK_CAPITAL_SHORTFALL", "预测 CET1 低于情景约束，剩余收益估值暂停"),
                                   "scenario": scenario["id"]})
        absolute = valuation["absolute"][scenario["id"]]
        if absolute["terminal_share"] is not None and absolute["terminal_share"] > D("0.75"):
            audit["flags"].append({**_issue("TERMINAL_VALUE_CONCENTRATION", "终值现值超过估算价值的 75%，复核长期假设"),
                                   "scenario": scenario["id"]})
        if absolute["equity_value"] is not None and absolute["equity_value"] < ZERO:
            audit["flags"].append({**_issue("NEGATIVE_EQUITY_VALUE", "估算权益余值为负，复核资本结构"),
                                   "scenario": scenario["id"]})
    audit["checks"] = checks
    if history:
        audit["status"] = ("ready" if all(check["status"] == "pass" for check in checks)
                           and not any(row["flags"] for row in audit["history"]) else "partial")
    return audit


def _json(value):
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value else "0"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json(v) for v in value]
    return value


def evaluate(payload: dict) -> dict:
    """Evaluate caller-provided annual facts and three explicit scenario inputs."""
    payload = _mapping(payload, "payload")
    symbol = _symbol(payload.get("symbol"), "symbol")
    industry = _industry(payload.get("industry"))
    currency = payload.get("currency")
    if currency not in ("CNY", "USD"):
        raise ValueError("currency 必须是 CNY 或 USD")
    synthetic = payload.get("synthetic", False)
    if type(synthetic) is not bool:
        raise ValueError("synthetic 必须是布尔值")
    as_of = _date(payload.get("as_of"), "as_of")
    if not synthetic and as_of and as_of > date.today():
        raise ValueError("as_of \u4e0d\u80fd\u662f\u672a\u6765\u65e5\u671f")
    price_date = _date(payload.get("price_date"), "price_date")
    if (as_of and price_date and price_date > as_of) or (not synthetic and price_date and price_date > date.today()):
        raise ValueError("价格日期晚于取数截止")
    price = _positive(payload.get("price"), "price")

    with localcontext() as context:
        context.prec = 50
        history = _history(payload.get("history", []), currency, as_of)
        if not synthetic and any(row.get(key) and row[key] > date.today() for row in history for key in ("period_end", "disclosed_date")):
            raise ValueError("\u5386\u53f2\u6570\u636e\u65e5\u671f\u4e0d\u80fd\u662f\u672a\u6765")
        last = history[-1] if history else {}
        specs = _schema(industry)
        assumptions = _assumptions(payload.get("assumptions", {}), specs)
        scenarios = [_forecast(industry, case, last, assumptions[case], synthetic) for case in SCENARIOS]
        absolute = {case["id"]: _absolute(industry, last, case, assumptions[case["id"]]) for case in scenarios}
        base = next(case for case in scenarios if case["id"] == "base")
        valuation = {
            "absolute": absolute,
            "sensitivity": _sensitivity(industry, last, base, assumptions["base"], absolute["base"]),
            "relative": _relative(industry, last, payload.get("peers", []), price_date, currency, symbol, synthetic),
            "reverse": _reverse(industry, last, base, absolute["base"], price, price_date),
            "fiscal_year": last.get("year"), "price": price, "price_date": price_date,
            "discount_timing": "基准时点为最近历史财年期末，按整年年末现金流折现；现价对比未作不足整年调整",
        }
        return _json({
            "version": VERSION, "symbol": symbol, "industry": industry, "currency": currency,
            "synthetic": synthetic, "history": history, "as_of": as_of,
            "history_origin": "synthetic_example" if synthetic else "caller_provided",
            "industry_label": INDUSTRIES[industry], "assumption_schema": [spec.schema() for spec in specs],
            "assumptions": assumptions, "scenarios": scenarios, "valuation": valuation,
            "audit": _audit(history, scenarios, valuation, industry, synthetic),
            "notes": [
                "示例参数仅供编辑，未填入的字段不会参与计算",
                "收益与现金流为情景估算，未计亏损抵税、再融资及预测股数加权",
                "每股情景与敏感性使用历史普通股份数，预测 EPS 使用情景股份数",
            ] + ({
                "bank": ["资本桥按净利润及分红滚动 CET1，资本需求由情景风险加权资产和资本率约束给出"],
                "resources": ["三年后延续最后一年产量与单位经济性直至储量耗尽；按比例计入尾年并于耗尽时结算营运资本和关闭成本"],
                "software": ["订阅收入以期初与期末 ARR 均值近似，费用率应包含经常性股权激励"],
            }.get(industry, [])),
        })
