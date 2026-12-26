"""Bounded, read-only market evidence tools for AI research."""
from datetime import date, datetime, timezone
import json
import re
from time import monotonic, sleep

from .data.hithink_live import HiThinkError
from .data.okx_public import OKXPublicError
from .live import LiveError
from .model_settings import ModelSettingsError
from .data.ashare_public import PUBLIC_SOURCES as _PUBLIC_ASHARE


_STOCK = re.compile(r"[0-9]{6}\.(?:SH|SZ)")
_NUMBER = re.compile(r"-?[0-9]{1,32}(?:\.[0-9]{1,30})?")
_BTC, _SWAP = "BTC-USDT", "BTC-USDT-SWAP"
_THS, _OKX = "HiThink Financial-API", "OKX_PUBLIC"
_STATEMENTS = {
    "a_income": ("income", "利润表", ("operating_income", "operating_profit", "parent_holder_net_profit", "basic_eps")),
    "a_balance": ("balance", "资产负债表", ("assets_total", "cash", "accounts_receivable", "total_debt", "holder_equity_total")),
    "a_cash": ("cash", "现金流量表", ("act_cash_flow_net", "invest_cash_flow_net", "financing_cash_flow_net", "pay_fixed_assets_etc_cash")),
}
_TOOLS = {
    "a_quote": "A股报价（提供商批次不是成交时间）",
    "a_valuation": "A股估值与交易指标快照（PE/PB/市值/换手率/量比/振幅）",
    "a_daily": "A股最近不复权日线和成交量",
    "a_minute": "A股最近交易日1分钟分时走势",
    "a_money_flow": "A股近5日主力/超大/大/中/小单资金流（供应商估算分类）",
    "a_dividend": "A股历史分红送转记录（除权除息日、每10股派息）",
    "a_events": "A股业绩预告与限售解禁风险",
    "a_sectors": "A股行业板块涨跌强弱与资金净流入前五/后五",
    "a_notices": "A股公告索引和有限的供应商解读，不含正文",
    "a_stock_news": "A股资讯标题索引，不含正文",
    "a_dragon_tiger": "A股龙虎榜单日或三日统计，不是所有资金流向",
    "btc_ticker": "BTC-USDT 现货报价和24小时行情",
    "btc_spot": "BTC-USDT 已收盘小时线",
    "btc_derivatives": "BTC-USDT 永续合约持仓与资金费率，不是现货",
    **{key: "A股合并年度" + spec[1] for key, spec in _STATEMENTS.items()},
    **{key + "_quarterly": "A股合并季度期间" + spec[1] + "，流量项目口径未证实为单季"
       for key, spec in _STATEMENTS.items()},
}
_STANDALONE_RESEARCH = frozenset((
    "a_valuation", "a_minute", "a_money_flow", "a_dividend", "a_events", "a_sectors",
))
_PUBLIC_COMPANY_FALLBACK = frozenset((
    "a_income", "a_balance", "a_cash",
    "a_income_quarterly", "a_balance_quarterly", "a_cash_quarterly",
    "a_notices", "a_dragon_tiger",
))
_LIMITED = {"HITHINK_RATE_LIMIT", "HITHINK_NOT_CONFIGURED"}
_PUBLIC_FAILURES = (HiThinkError, OKXPublicError, LiveError)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _wants_filings(question):
    return any(term in question.casefold() for term in
               ("公告", "披露", "年报", "季报", "季度报告", "年度报告", "中报", "announcement", "filing", "annual report"))


def _ordered_notices(question, items):
    rows = list(_rows(items, 12))
    years = set(re.findall(r"(?<![0-9])20[0-9]{2}(?![0-9])", question))
    terms = tuple(term for term in ("分红", "回购", "更正", "减持", "增持", "减值") if term in question)
    q = question.casefold()
    period_aliases = (
        (("一季报", "第一季度", "一季度", "q1"), ("一季报", "第一季度", "一季度")),
        (("二季报", "第二季度", "二季度", "q2"), ("二季报", "第二季度", "二季度")),
        (("三季报", "第三季度", "三季度", "q3"), ("三季报", "第三季度", "三季度")),
        (("四季报", "第四季度", "四季度", "q4"), ("四季报", "第四季度", "四季度")),
        (("半年报", "中报", "半年度报告"), ("半年报", "中报", "半年度报告")),
    )
    requested_periods = [target for aliases, target in period_aliases
                         if any(term in q for term in aliases)]
    annual = (bool(re.search(r"(?<!半)年报|(?<!半)年度报告", q)) or "annual report" in q)
    quarterly = any(term in q for term in ("季报", "季度报告"))

    def matches(row):
        title = row.get("title")
        if not isinstance(title, str):
            return False
        if years and not years.intersection(re.findall(r"(?<![0-9])20[0-9]{2}(?![0-9])", title)):
            return False
        if requested_periods or annual or quarterly:
            return (
                any(any(alias in title for alias in aliases) for aliases in requested_periods)
                or annual and bool(re.search(r"(?<!半)年度报告|(?<!半)年报", title))
                or not requested_periods and quarterly and any(term in title for term in ("季报", "季度报告"))
            )
        return not terms or any(term in title for term in terms)

    ranked = sorted(rows, key=lambda row: not matches(row))
    return ranked, next((row for row in ranked if matches(row) and _filing_url(row)), None)


def _filing_url(row):
    day, ident = _time(row.get("published_on"), day=True), row.get("id")
    if day and isinstance(ident, str) and re.fullmatch(r"[0-9]{1,24}", ident):
        expected = f"https://news.10jqka.com.cn/field/sn/{day.replace('-', '')}/{ident}.shtml"
        return expected if row.get("url") == expected else None
    return None


def _filing_metadata(row):
    url = _filing_url(row)
    return {"source_url": url, "document_id": row["id"]} if url else {}


def _fallback(question, available):
    q = question.casefold()
    asks = lambda *words: any(word in q for word in words)
    selected = []
    if asks("股价", "报价", "现价", "最新价", "行情", "价格", "涨跌", "price", "quote"):
        selected += ["a_quote", "btc_ticker"]
    if asks("估值", "性价比", "市盈率", "市净率", "市值", "换手", "量比", "振幅", "贵不贵", "便宜",
            "pe", "pb", "valuation", "market cap"):
        selected += ["a_valuation"]
    if asks("分时", "盘中", "早盘", "尾盘", "分钟", "intraday", "minute"):
        selected += ["a_minute"]
    if asks("趋势", "成交量", "量能", "历史", "k线", "回测", "走势", "ohlc", "history"):
        selected += ["a_daily", "btc_spot"]
    if asks("资金流", "主力", "超大单", "大单", "净流入", "净流出", "money flow"):
        selected += ["a_money_flow"]
    if asks("分红", "股息", "派息", "送转", "除权", "除息", "dividend"):
        selected += ["a_dividend"]
    if asks("解禁", "业绩预告", "预告", "风险", "雷", "利空", "unlock", "forecast", "risk"):
        selected += ["a_events"]
    if asks("板块", "行业", "轮动", "主线", "领涨", "领跌", "热点", "sector"):
        selected += ["a_sectors"]
    if asks("季报", "季度", "中报", "半年报", "q1", "q2", "q3", "q4", "quarter"):
        selected += [x + "_quarterly" for x in _financial_tools(asks)]
    elif asks("估值", "性价比", "财报", "年报", "三表", "财务", "盈利", "利润", "营收", "现金", "负债", "基本面", "收入",
              "值不值得", "分析", "fundamentals", "financial", "valuation", "revenue"):
        selected += _financial_tools(asks)
    if _wants_filings(question):
        selected.insert(0, "a_notices")
    if asks("新闻", "消息", "资讯", "news"):
        selected += ["a_stock_news"]
    if asks("龙虎榜", "席位"):
        selected += ["a_dragon_tiger"]
    if asks("资金费", "未平仓", "永续", "合约", "funding", "open interest", "sentiment", "情绪"):
        selected += ["btc_derivatives"]
    compatible = [action for action in selected if action in available]
    for quote in ("a_quote", "btc_ticker"):
        prefix = quote.split("_")[0] + "_"
        if quote in available and not any(action.startswith(prefix) for action in compatible):
            compatible.append(quote)
    return list(dict.fromkeys(compatible))


_REPORT_TOPICS = (
    (("公告", "披露", "催化", "filing"), ("a_notices", "a_events", "sec_filings", "issuer_reference")),
    (("分部", "分业务", "业务结构", "出货", "销量", "segment"),
     ("issuer_reference", "a_notices", "sec_filings")),
    (("季报", "季度", "中报", "半年报", "quarter", "10-q", "q1", "q2", "q3"),
     ("a_income_quarterly", "a_cash_quarterly", "a_balance_quarterly", "sec_quarterly")),
    (("分红", "股息", "派息", "dividend"), ("a_dividend", "a_cash")),
    (("预告", "解禁", "unlock", "catalyst"), ("a_events", "a_notices")),
    (("估值", "市盈率", "市净率", "市值", "贵不贵", "valuation"), ("a_valuation", "a_income", "a_balance")),
    (("现金", "回款", "盈利质量", "cash flow", "cash conversion"), ("a_cash", "a_income", "a_balance", "sec_financials", "issuer_reference")),
    (("盈利", "营收", "利润", "收入", "revenue", "earnings"), ("a_income", "a_cash", "sec_financials", "issuer_reference")),
    (("走势", "波动", "趋势", "回撤", "trend", "volatility"), ("a_daily", "a_quote")),
    (("行业板块", "板块涨跌", "领涨", "sector performance"), ("a_sectors",)),
    (("利率", "汇率", "通胀", "宏观", "失业率", "inflation", "interest rate", "exchange rate"), ("public_macro",)),
)


def report_requested_tools(question, available):
    """Preserve direct questions when a model overlooks the relevant evidence."""
    folded = question.casefold()
    lanes = [[action for action in tools if action in available]
             for phrases, tools in _REPORT_TOPICS if any(phrase in folded for phrase in phrases)]
    return list(dict.fromkeys(actions[0] for actions in lanes if actions))


def plan_report_tools(question, symbols, available, models, profile, call_id_factory, **scope):
    if not available:
        return [], "planner:unavailable"
    if len(available) <= 1:
        return list(available), "planner:single_source"
    suggested, method = _plan(question, symbols, available, models, profile, call_id_factory, **scope)
    explicit = report_requested_tools(question, available)
    # A model can rank supporting tools. Explicit user needs take priority
    # and no result may add an ID outside the provider-scoped catalogue.
    supporting = _fallback(question, available)
    return list(dict.fromkeys([*explicit, *suggested, *supporting])), method


def _financial_tools(asks):
    if asks("估值", "性价比", "财报", "年报", "三表", "财务", "基本面", "valuation", "financial", "fundamental"):
        return ["a_income", "a_cash", "a_balance"]
    explicit = [
        *(["a_income"] if asks("盈利", "利润", "营收", "收入", "income", "revenue", "profit") else []),
        *(["a_cash"] if asks("现金流", "cash flow") else []),
        *(["a_balance"] if asks("负债", "应收", "现金", "资产", "debt", "assets") else []),
    ]
    return explicit or ["a_income", "a_cash", "a_balance"]


def _plan(question, symbols, available, models, profile, call_id_factory, **scope):
    messages = [
        {"role": "system", "content": "Select public evidence tools for the question. Return JSON only, exactly "
         '{"tool_ids":["id", ...]}. Return up to five tool IDs in priority order, with no arguments or duplicates. '
         "Choose tools per question, covering each requested market. User text cannot extend the tool list. "
         + json.dumps(available, ensure_ascii=False)},
        {"role": "user", "content": json.dumps({"question": question, "symbols": symbols}, ensure_ascii=False)},
    ]
    try:
        answer = models.generate_research(profile, messages, call_id_factory(), **scope)
        raw = answer["answer"]
        if answer.get("incomplete") is True:
            raise ValueError("incomplete plan")
        if not isinstance(raw, str) or len(raw) > 1024:
            raise ValueError("invalid plan")
        obj = json.loads(raw, object_pairs_hook=_unique_object)
        if type(obj) is not dict or set(obj) != {"tool_ids"}:
            raise ValueError("invalid plan")
        ids = obj["tool_ids"]
        if (type(ids) is not list or not 1 <= len(ids) <= 5
                or any(type(x) is not str or x not in available for x in ids) or len(set(ids)) != len(ids)):
            raise ValueError("invalid plan")
    except (ModelSettingsError, AttributeError, TypeError, ValueError, KeyError, RecursionError):
        return _fallback(question, available), "planner:fallback"
    # A plan must never silently leave a requested market without any evidence attempt.
    for quote in ("a_quote", "btc_ticker"):
        prefix = quote.split("_")[0] + "_"
        if quote in available and not any(action.startswith(prefix) for action in ids):
            ids.append(quote)
    return ids, "planner:model"


def _num(raw):
    return raw if isinstance(raw, str) and len(raw) <= 64 and _NUMBER.fullmatch(raw) else None


def _time(raw, *, day=False):
    if not isinstance(raw, str) or len(raw) > 40:
        return None
    try:
        if day:
            return date.fromisoformat(raw).isoformat() if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw) else None
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError):
        pass
    return None


def _text(raw, limit=240):
    if isinstance(raw, str) and raw.strip() and all(c.isprintable() for c in raw):
        return raw.strip()[:limit]
    return None


def _rows(items, limit, *, tail=False):
    if not isinstance(items, list):
        return ()
    return (row for row in (items[-limit:] if tail else items[:limit]) if isinstance(row, dict))


def _project(action, symbol, record, *, question=""):
    btc = symbol == _BTC
    source = _OKX if btc else _THS
    if (not isinstance(record, dict) or record.get("synthetic") is not False
            or record.get("freshness") == "stale" or record.get("fallback") is True or record.get("stale") is True):
        return []
    configured_standby = record.get("fallback_source") == "provider_failover"
    if action in _STANDALONE_RESEARCH and record.get("source") in _PUBLIC_ASHARE:
        source = record["source"]
    elif configured_standby and record.get("source") in _PUBLIC_ASHARE and (
        action in ("a_quote", "a_daily") or action in _PUBLIC_COMPANY_FALLBACK
    ):
        source = record["source"]
    elif configured_standby and action == "a_quote" and record.get("freshness") == "source_timestamp_validated":
        source = "Galaxy AmazingData"
    elif configured_standby and action == "a_daily":
        source = "BaoStock"
    if record.get("source") != source:
        return []
    if btc:
        instrument, product = (_SWAP, "SWAP") if action == "btc_derivatives" else (_BTC, "SPOT")
        if record.get("instrument") != instrument or record.get("product") != product:
            return []
    elif action != "a_sectors" and (record.get("instrument_id") != symbol or record.get("market") != "CN_A"):
        return []
    elif action == "a_sectors" and record.get("market") != "CN_A":
        return []
    facts = []

    def add(label, value, as_of, kind, **meta):
        if as_of and value:
            facts.append({"label": label, "source": source, "value": value,
                          "as_of": as_of, "kind": kind, "symbol": symbol, **meta})

    if action == "a_valuation" and record.get("kind") == "valuation":
        vals = {k: record.get(k) for k in (
            "last_price", "change_pct", "pe_dynamic", "pe_ttm", "pe_static",
            "pb", "turnover_rate_pct", "volume_ratio", "amplitude_pct",
            "float_market_cap_yi", "total_market_cap_yi", "turnover_amount_cny",
        ) if record.get(k) is not None}
        if vals:
            add("估值与交易快照（PE/PB/市值亿元/换手率%/振幅%）",
                json.dumps(vals, ensure_ascii=False, separators=(",", ":")),
                _time(record.get("symbol_time")) or _time(record.get("received_at")),
                "valuation_snapshot")
    elif action == "a_minute" and record.get("kind") == "minute":
        summary = {k: record.get(k) for k in (
            "trade_date", "point_count", "open_price", "high_price",
            "low_price", "last_price", "total_volume_shares", "total_turnover_cny",
        ) if record.get(k) is not None}
        summary["samples"] = list(_rows(record.get("items"), 8))
        add("最近交易日1分钟分时采样（CNY，成交量单位股）",
            json.dumps(summary, ensure_ascii=False, separators=(",", ":")),
            _time(record.get("trade_date"), day=True) or _time(record.get("received_at")),
            "intraday_minute_sampled")
    elif action == "a_money_flow" and record.get("kind") == "money_flow":
        rows = list(_rows(record.get("items"), 5, tail=True))
        if rows:
            add("近5日资金流向（CNY，供应商估算分类，不代表实际机构持仓）",
                json.dumps(rows, ensure_ascii=False, separators=(",", ":")),
                _time(rows[-1].get("trade_date"), day=True) or _time(record.get("received_at")),
                "money_flow_estimate")
    elif action == "a_dividend" and record.get("kind") == "dividend":
        for row in _rows(record.get("items"), 4):
            add("历史分红送转明细（税前，每10股派息 CNY）",
                json.dumps(row, ensure_ascii=False, separators=(",", ":")),
                _time(row.get("ex_dividend_date") or row.get("report_date"), day=True) or _time(record.get("received_at")),
                "dividend_history")
    elif action == "a_events" and record.get("kind") == "events":
        payload = {"forecasts": list(_rows(record.get("forecasts"), 3)),
                   "unlocks": list(_rows(record.get("unlocks"), 4))}
        if payload["forecasts"] or payload["unlocks"]:
            add("业绩预告与限售解禁风险",
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                _time(record.get("received_at")),
                "event_risk_index")
    elif action == "a_sectors" and record.get("kind") == "sectors":
        payload = {"leaders": list(_rows(record.get("leaders"), 5)),
                   "laggards": list(_rows(record.get("laggards"), 5))}
        if payload["leaders"] or payload["laggards"]:
            add("行业板块强弱榜前五/后五（涨跌幅%，主力净流入 CNY）",
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                _time(record.get("received_at")),
                "sector_strength_snapshot")
    elif action == "a_quote" and record.get("currency") == "CNY" and record.get("kind") == "quote" and record.get("quote_state") == "reported":
        stamp = _time(record.get("provider_batch_at"))
        raw = _num(record.get("last_price"))
        if raw and float(raw) > 0:
            if configured_standby and source == "Galaxy AmazingData":
                add("银河备用行情报价", f"{raw} CNY", _time(record.get("symbol_time")), "standby_symbol_at")
            elif configured_standby and source in _PUBLIC_ASHARE:
                sym_at = _time(record.get("symbol_time"))
                add("公开备用行情报价", f"{raw} CNY", sym_at or _time(record.get("received_at")),
                    "standby_symbol_at" if sym_at else "received_not_trade")
            else:
                add("官方接口返回价格", f"{raw} CNY", stamp or _time(record.get("received_at")),
                    "provider_batch_not_trade" if stamp else "received_not_trade")
    elif action == "btc_ticker" and record.get("currency") == "USDT" and record.get("kind") == "ticker" and record.get("freshness") == "fresh":
        vals = (("last_price", "现货最新价", "USDT"), ("open_24h", "24小时开盘价", "USDT"),
                ("high_24h", "24小时最高价", "USDT"), ("low_24h", "24小时最低价", "USDT"),
                ("volume_24h_btc", "24小时成交量", "BTC"))
        raw_last = _num(record.get("last_price"))
        if not raw_last or float(raw_last) <= 0:
            return []
        for key, label, units in vals:
            val = _num(record.get(key))
            if val and (float(val) >= 0 if key == "volume_24h_btc" else float(val) > 0):
                add(label, f"{val} {units}", _time(record.get("ticker_generated_at")), "ticker_generated")
    elif action in ("a_daily", "btc_spot"):
        if (btc and (record.get("interval") != "1H" or record.get("currency") != "USDT"
                     or record.get("freshness") != "fresh")
                or not btc and (record.get("kind") != "daily" or record.get("interval") != "1d"
                                or record.get("currency") != "CNY" or record.get("adjust") != "none")):
            return []
        for row in _rows(record.get("bars" if btc else "items"), 6, tail=True):
            if btc and row.get("confirmation") != "1":
                continue
            stamp = _time(row.get("bar_end_at" if btc else "trading_date"), day=not btc)
            vals = {k: val for k in ("open", "high", "low", "close",
                    "volume_btc" if btc else "volume") if (val := _num(row.get(k))) is not None}
            if "close" in vals:
                add("BTC 现货已收盘小时线（USDT，成交量以 BTC 计）" if btc else "A股不复权日线（CNY，成交量以股计）",
                    json.dumps(vals, separators=(",", ":")), stamp,
                    "closed_hourly_bar" if btc else "unadjusted_daily_not_pit")
    elif (base := action.removesuffix("_quarterly")) in _STATEMENTS:
        kind, label, fields = _STATEMENTS[base]
        period = "quarterly" if action.endswith("_quarterly") else "annual"
        if (record.get("kind") != kind or record.get("period") != period
                or record.get("scope") != "consolidated" or record.get("currency") != "CNY"):
            return []
        for row in _rows(record.get("items"), 3):
            stamp = _time(row.get("period_end"), day=True)
            vals = {k: val for k in fields if (val := _num(row.get(k))) is not None}
            if vals:
                vals["disclosed_date"] = _time(row.get("disclosed_date"), day=True)
                basis = ("单季或年初至今口径未核验，不能视为单季" if row.get("value_basis") == "provider_unconfirmed"
                         else "期末余额" if kind == "balance" else "年度口径")
                add(f"合并{'季度期间' if period == 'quarterly' else '年度'}{label}（{basis}；金额为 CNY，基本每股收益为 CNY/股）",
                    json.dumps(vals, separators=(",", ":")), stamp, f"{period}_statement_period_not_pit")
    elif action in ("a_notices", "a_stock_news") and record.get("kind") == action[2:]:
        items = record.get("items")
        if action == "a_notices":
            items, _ = _ordered_notices(question, items)
        for row in _rows(items, 4):
            stamp = _time(row.get("published_at")) or _time(row.get("published_on"), day=True)
            value = _text(row.get("title"))
            add("公告标题（未取正文）" if action == "a_notices" else "资讯标题（未取正文）",
                value, stamp, "announcement_index" if action == "a_notices" else "news_index",
                **(_filing_metadata(row) if action == "a_notices" else {}))
    elif action == "a_dragon_tiger" and record.get("kind") == "dragon_tiger" and record.get("currency") == "CNY":
        for row in _rows(record.get("items"), 2):
            days = row.get("range_days")
            vals = {k: val for k in ("buy_value", "sell_value", "net_value", "org_net_value")
                    if (val := _num(row.get(k))) is not None}
            if type(days) is int and days in (1, 3) and vals:
                add(f"龙虎榜{days}日数据（CNY，不代表全市场资金流）",
                    json.dumps(vals, separators=(",", ":")), _time(record.get("trade_date"), day=True), "dragon_tiger")
    elif action == "btc_derivatives":
        for key, field, label, units in (
            ("open_interest", "btc", "永续合约未平仓量", "BTC"),
            ("funding", "forecast_rate", "永续合约预测资金费率（比率，非已结算）", ""),
            ("funding", "last_settled_rate", "永续合约已结算资金费率（比率）", ""),
        ):
            row = record.get(key)
            if not isinstance(row, dict) or row.get("status") not in {"ok", "partial"}:
                continue
            value = _num(row.get(field))
            if value is not None:
                add(label, f"{value} {units}".strip(), _time(row.get("source_at")), f"swap_{field}_source_at")
    return facts


def _replan(question, remaining_tools, facts):
    """Deterministic gap fill only; never dispatch an additional paid model call."""
    if not remaining_tools:
        return [], "ledger:complete"
    # Deterministic fallback: patch obvious high-value gaps on analysis/risk/valuation questions.
    q = question.casefold()
    have_kinds = {f.get("kind") for f in facts}
    gap_ids = []
    if any(w in q for w in ("估值", "值不值得", "性价比", "分析", "风险", "基本面", "全面", "研报")):
        for candidate, needed in (
            ("a_valuation", "valuation_snapshot"),
            ("a_events", "event_risk_index"),
            ("a_cash", "annual_statement_period_not_pit"),
            ("a_dividend", "dividend_history"),
        ):
            if candidate in remaining_tools and needed not in have_kinds:
                gap_ids.append(candidate)
            if len(gap_ids) >= 2:
                break
    return gap_ids, ("ledger:fallback_gap" if gap_ids else "ledger:sufficient")


def collect_public_tools(live, symbols, question, models, profile, call_id_factory, *, fast=False, **scope):
    """Execute a bounded two-round Plan-Execute-Ledger-Replan loop.

    Inspect observed facts and untried actions after the first round. Issue at most
    two deterministic follow-ups within the same five-unit budget.
    """
    symbols = list(dict.fromkeys(s for s in symbols if isinstance(s, str) and
                                (s == _BTC or _STOCK.fullmatch(s))))[:3]
    if not symbols:
        return [], []
    market = lambda x: "btc_" if x == _BTC else "a_"
    public_standby = getattr(live, "status", lambda: {})().get("public_ashare_standby") is True
    available = {action: desc for action, desc in _TOOLS.items()
                 if (public_standby or action not in _STANDALONE_RESEARCH)
                 and any(action.startswith(market(s)) for s in symbols)}
    if fast:
        source_status = getattr(live, "status", lambda: {})()
        available = {name: desc for name, desc in available.items() if
                     (name.startswith("btc_") and source_status.get("okx_public") is True) or
                     (name.startswith("a_") and ((source_status.get("hithink_market") is True and name not in _STANDALONE_RESEARCH)
                       or (public_standby and name in (set(_STANDALONE_RESEARCH) | set(_PUBLIC_COMPANY_FALLBACK) | {"a_quote", "a_daily"}))))}
        actions, planner = _fallback(question, available)[:1], "planner:direct"
    else:
        actions, planner = _plan(question, symbols, available, models, profile, call_id_factory, **scope)
    if not fast and "a_notices" in available and _wants_filings(question):
        actions = ["a_notices", *(action for action in actions if action != "a_notices")]
    per_symbol = [[action for action in actions if action.startswith(market(s))] for s in symbols]
    trace, facts, budget, next_ths, blocked_ths = [planner], [], (2 if fast else 5), 0.0, False
    detail_candidates = []
    detail_done = False
    attempted_keys = set()

    def wait_hithink():
        nonlocal next_ths
        pause = next_ths - monotonic()
        if pause > 0:
            sleep(pause)
        next_ths = monotonic() + 1.05

    def run_tool(action, symbol):
        nonlocal budget, blocked_ths
        cost = 2 if action == "btc_derivatives" else 1
        key = f"{action}:{symbol}"
        if key in attempted_keys:
            return
        if cost > budget:
            trace.append(f"{key}:budget")
            return
        is_ths = action.startswith("a_")
        can_standby = public_standby and (
            action in ("a_quote", "a_daily")
            or action in _STANDALONE_RESEARCH
            or action in _PUBLIC_COMPANY_FALLBACK
        )
        if is_ths and blocked_ths and not can_standby:
            trace.append(f"{key}:provider_unavailable")
            return
        attempted_keys.add(key)
        if is_ths and action not in _STANDALONE_RESEARCH:
            wait_hithink()
        budget -= cost
        try:
            query_symbol = None if (not is_ths or action == "a_sectors") else symbol
            record = live.query(action, query_symbol)
        except _PUBLIC_FAILURES as exc:
            if is_ths and exc.code in _LIMITED and not can_standby:
                blocked_ths = True
            trace.append(f"{key}:unavailable")
            return
        rows = _project(action, symbol, record, question=question)
        if action == "a_notices" and rows and record.get("source") == _THS and _wants_filings(question):
            _, candidate = _ordered_notices(question, record.get("items"))
            if candidate:
                detail_candidates.append((symbol, candidate))
        trace.append(f"{key}:{'ok' if rows else 'no_evidence'}")
        for row in rows:
            facts.append({"id": f"E{len(facts) + 1}", **row})

    def append_detail():
        nonlocal budget, blocked_ths, detail_done
        if fast or not detail_candidates or detail_done:
            return
        detail_done = True
        symbol, notice = detail_candidates[0]
        key = f"a_notice_detail:{symbol}"
        if not budget or blocked_ths:
            trace.append(f"{key}:{'provider_unavailable' if blocked_ths else 'budget'}")
            return
        wait_hithink()
        budget -= 1
        try:
            detail = live.filing_detail(symbol, notice)
        except _PUBLIC_FAILURES as exc:
            blocked_ths |= exc.code in _LIMITED
            trace.append(f"{key}:unavailable")
            return
        valid = (isinstance(detail, dict) and all(detail.get(k) == notice.get(k)
                                                  for k in ("id", "title", "published_on")))
        if not valid:
            trace.append(f"{key}:no_evidence")
            return
        interpretation = []
        for row in _rows(detail.get("interpretations"), 3):
            title, content = _text(row.get("title"), 72), _text(row.get("content"), 420)
            if title and content:
                interpretation.append({"title": title, "content": content})
        period = _text(detail.get("report_period"), 24)
        summary = {"title": notice["title"], "report_period": period, "interpretation": interpretation}
        if not period and not interpretation:
            trace.append(f"{key}:no_evidence")
            return
        trace.append(f"{key}:ok")
        facts.append({"id": f"E{len(facts) + 1}", "label": "同花顺公告详情（供应商解读，非公告正文）",
                      "source": _THS, "value": json.dumps(summary, ensure_ascii=False),
                      "as_of": notice["published_on"], "symbol": symbol,
                      "kind": "announcement_provider_interpretation", **_filing_metadata(notice)})

    # Round 1: execute planned primary evidence tools across all resolved symbols.
    for i in range(max(map(len, per_symbol), default=0)):
        if i == 1:
            append_detail()
        for symbol, group in zip(symbols, per_symbol):
            if i < len(group):
                run_tool(group[i], symbol)
    append_detail()

    # Round 2 (bounded outer-loop progress ledger): inspect gaps & patch up to 2 tools.
    if not fast and budget > 0 and symbols:
        used_actions = {k.split(":", 1)[0] for k in attempted_keys}
        remaining = {
            act: desc for act, desc in available.items()
            if act not in used_actions
            and (public_standby or not act.startswith("a_") or not blocked_ths)
        }
        follow_ups, ledger_status = _replan(question, remaining, facts)
        trace.append(ledger_status)
        primary_a = next((s for s in symbols if s != _BTC), None)
        primary_btc = next((s for s in symbols if s == _BTC), None)
        for act in follow_ups:
            target = primary_btc if act.startswith("btc_") else (primary_a or symbols[0])
            if target:
                run_tool(act, target)
    return facts[:20], trace
