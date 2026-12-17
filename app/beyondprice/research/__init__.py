"""Deterministic and offline research for the synthetic 0.1.0 data slice."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
import re

_MARKETS = {
    "CN_A": ("equity", "CNY", "financial_fact"),
    "BTC": ("spot", "USDT", "candle"),
}
_TERMS = {
    "CN_A": ("财务", "财报", "利润", "现金流", "回款", "经营", "披露", "报告", "公告", "基本面"),
    "BTC": ("比特币", "btc", "价格", "收盘", "走势", "涨跌", "k线", "现货", "行情", "成交量"),
}
_GENERIC = ("总结", "摘要", "复核", "分析", "研究", "快照", "查看", "最近", "证据")
_RECOMMENDATION = (
    "买不买", "卖不卖", "买还是卖", "能买吗", "可以买", "可以卖", "该买吗", "能买入",
    "能卖出", "应该买入", "应该卖出", "是否买入", "是否卖出", "要不要买", "要不要卖", "该不该买", "买多少", "卖多少", "买卖建议",
    "怎么交易", "如何下单", "帮我下单", "帮我买", "帮我卖", "帮我买入", "帮我卖出",
    "买入建议", "卖出建议", "交易信号", "目标价", "给我推荐", "推荐股票", "推荐标的",
    "止损价", "买入价", "卖出价", "加仓吗", "减仓吗", "仓位建议", "开多", "开空",
)
_LABELS = {"net_profit_attributable": "归母净利润", "operating_cash_flow": "经营活动现金流量净额"}
_LIMITS = {
    "unsupported_scope": "当前仅支持样例 A 股和 BTC 现货，不能确认这次的市场或标的。",
    "invalid_context": "研究快照无效，暂不能复核事实。",
    "scope_mismatch": "研究证据或事实不属于当前标的与报价口径，本次不采用。",
    "missing_evidence": "缺少截至指定时点可用且能复核的证据。",
    "invalid_fact": "至少一项数值、时点或证据口径无法核对，已剔除。",
    "conflicting_facts": "同口径证据存在多个结果，本次不选择其中一个作为事实。",
    "incomplete_cash_profit_pair": "缺少同一报告期的净利润与经营现金流，不能比较两者。",
    "incomplete_candles": "已完结的同场所现货 K 线不足、不连续或覆盖不明，不能确认区间涨跌。",
    "unsupported_question": "当前规则只能摘要已提供的证据，不能完整回答这个问题。",
    "unsupported_request": "此处仅做只读研究，不提供买卖、个性化仓位建议或下单。",
    "snapshot_incomplete": "适配器标记快照不完整；结果只覆盖已核实的数据。",
}
_NUM = re.compile(r"[+-]?\d{1,24}(?:\.\d{1,12})?\Z", re.ASCII)
_SAFE_ID = re.compile(r"[A-Za-z0-9_.-]{1,120}\Z")
_EVIDENCE_FIELDS = (
    "id", "kind", "market", "instrument_id", "venue", "instrument_type", "quote_currency",
    "source", "locator", "original_text", "available_at", "effective_available_at", "observed_at",
    "synthetic", "report_period_end", "report_period_start", "published_at", "supersedes_id", "bar_start_at", "bar_end_at", "interval", "is_closed",
)


def _instant(value):
    if not isinstance(value, str) or len(value) > 48 or "T" not in value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _day(value):
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        parsed = date.fromisoformat(value)
        return parsed if value == parsed.isoformat() else None
    except ValueError:
        return None


def _identifier(value):
    return isinstance(value, str) and _SAFE_ID.fullmatch(value) is not None


def _in_scope(row, scope):
    return isinstance(row, Mapping) and all(row.get(key) == value for key, value in scope.items())


def _evidence_row(row):
    # Return a copy of only approved printable fields, never URL, credentials or provider raw payload.
    clean = {}
    for key in _EVIDENCE_FIELDS:
        value = row.get(key)
        if isinstance(value, str) and len(value) <= 8192:
            clean[key] = value
        elif type(value) is bool:
            clean[key] = value
    return clean


def _limited(report, code):
    if not any(item["code"] == code for item in report["limitations"]):
        report["limitations"].append({"code": code, "text": _LIMITS[code]})


def _check(report, text, evidence_ids=()):
    report["next_checks"].append({"text": text, "evidence_ids": list(evidence_ids)})


def _claim(ids, label, value, unit, **extra):
    return {"id": extra.pop("id"), "label": label, "value": value, "unit": unit,
            "evidence_ids": list(ids), **extra}


def _render_equity(report, rows, evidence):
    cutoff = _instant(report["as_of"]).date()
    grouped = {}
    for row, ids, num in rows:
        metric = row.get("metric")
        if not isinstance(metric, str) or metric not in _LABELS:
            continue
        start = _day(row.get("report_period_start"))
        period = _day(row.get("report_period_end"))
        scope = "parent_attributable" if metric == "net_profit_attributable" else "consolidated"
        if (start is None or period is None or not start <= period <= cutoff
                or row.get("accounting_scope") != scope
                or any(evidence[i].get("kind") != "disclosure"
                       or _day(evidence[i].get("report_period_start")) != start
                       or _day(evidence[i].get("report_period_end")) != period for i in ids)):
            _limited(report, "invalid_fact")
            continue
        grouped.setdefault(period, {}).setdefault(metric, []).append((row, ids, num))
    if not grouped:
        _limited(report, "missing_evidence")
        _check(report, "确认报告是否已披露，再核对经营现金流和净利润各自的原文表格。")
        return
    period = max(grouped)
    selected = {}
    for metric in _LABELS:
        items = grouped[period].get(metric, [])
        if not items:
            continue
        distinct = {(t[2], t[0]["report_period_start"], t[0]["accounting_scope"]) for t in items}
        if len(distinct) != 1:
            _limited(report, "conflicting_facts")
            continue
        row, _, num = min(items, key=lambda item: item[0]["id"])
        ids = sorted({i for _, refs, _ in items for i in refs})
        selected[metric] = num, ids, row["report_period_start"]
        report["facts"].append(_claim(ids, _LABELS[metric], row["value"], row["unit"],
                                      id=row["id"], metric=metric, report_period_end=period.isoformat(),
                                      report_period_start=row["report_period_start"],
                                      accounting_scope=row["accounting_scope"]))
    if len(selected) != 2 or len({item[2] for item in selected.values()}) != 1:
        _limited(report, "incomplete_cash_profit_pair")
        _check(report, "等同一期的利润表和现金流量表齐全后再对照，不能拿上一期补这一期。")
        return
    profit, p_ids, _ = selected["net_profit_attributable"]
    cash, c_ids, _ = selected["operating_cash_flow"]
    ids = list(dict.fromkeys(p_ids + c_ids))
    relation = "低于" if cash < profit else ("高于" if cash > profit else "等于")
    report["interpretations"].append({
        "id": "cash_vs_profit", "text": f"同一报告期，经营活动现金流量净额{relation}归母净利润。归母利润和合并经营现金流不是同一核算范围，不是回款率，不能据此认定回款好坏。",
        "evidence_ids": ids,
    })
    _check(report, "核对同一期应收账款、存货及现金流量表附注；下一次披露后再看差距是否收窄。", ids)


def _render_btc(report, rows, evidence, partial):
    grouped = {}
    for row, ids, num in rows:
        if row.get("metric") != "close":
            continue
        start = _instant(row.get("bar_start_at"))
        end = _instant(row.get("bar_end_at"))
        if (row.get("is_closed") is not True or row.get("interval") != "1h" or start is None
                or end is None or end - start != timedelta(hours=1)
                or end > _instant(row.get("effective_available_at")) or num <= 0):
            _limited(report, "invalid_fact")
            continue
        mismatch = False
        for evidence_id in ids:
            item = evidence[evidence_id]
            if (item.get("kind") != "candle" or item.get("is_closed") is not True or item.get("interval") != "1h"
                    or _instant(item.get("bar_start_at")) != start
                    or _instant(item.get("bar_end_at")) != end
                    or _instant(item["effective_available_at"]) < end):
                mismatch = True
                break
        if mismatch:
            _limited(report, "invalid_fact")
            continue
        grouped.setdefault((start, end), []).append((row, ids, num))
    candles = []
    for (start, end), items in sorted(grouped.items()):
        if len({t[2] for t in items}) != 1:
            _limited(report, "conflicting_facts")
            continue
        row, _, num = min(items, key=lambda item: item[0]["id"])
        ids = sorted({i for _, refs, _ in items for i in refs})
        candles.append((start, end, row, ids, num))
    if candles:
        _, _, latest, last_ids, _ = candles[-1]
        report["facts"].append(_claim(last_ids, "最近可核对的已完结 1 小时现货收盘价", latest["value"], latest["unit"],
                                     id=latest["id"], metric="close", bar_end_at=latest["bar_end_at"], interval="1h"))
    contiguous = len(candles) >= 2 and all(a[1] == b[0] for a, b in zip(candles, candles[1:]))
    if partial or not contiguous or any(item["code"] in ("invalid_fact", "conflicting_facts") for item in report["limitations"]):
        _limited(report, "incomplete_candles")
        _check(report, "补齐同一交易场所、同一报价币已完结的 1 小时线后，再核对窗口涨跌。")
        return
    first, last = candles[0], candles[-1]
    with localcontext() as ctx:
        ctx.prec = 80
        move = ((last[4] - first[4]) / first[4] * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if move == 0:
        move = Decimal("0.00")
    report["facts"].insert(0, _claim(first[3], "窗口首个可核对的已完结 1 小时现货收盘价",
                                     first[2]["value"], first[2]["unit"], id=first[2]["id"], metric="close",
                                     bar_end_at=first[2]["bar_end_at"], interval="1h"))
    ids = list(dict.fromkeys(i for candle in candles for i in candle[3]))
    report["facts"].append(_claim(ids, "窗口内首末收盘价变化率", format(move, "f"), "%",
                                  id="derived:close_change_pct", metric="close_change_pct",
                                  formula="(last_close-first_close)/first_close*100", decimals=2,
                                  from_bar_end_at=first[2]["bar_end_at"], to_bar_end_at=last[2]["bar_end_at"]))
    report["interpretations"].append({"id": "window_close_change", "evidence_ids": ids,
        "text": "这是同一交易场所的已收盘样例窗口，不代表全市场，也不能据此预测下一根 K 线。"})
    _check(report, "待下一根 K 线完结后用相同口径重算；价格数据本身不能解释涨跌原因。", ids)


def _rule_question(value):
    return re.sub(r"\s+", "", value.casefold())


def build_report(context: dict, question: str) -> dict:
    """Return a JSON-safe report without I/O, wall clock or mutation.

    verified is fact binding inside the synthetic snapshot, not independent
    financial verification. limited preserves remaining verifiable facts.
    """
    question = question.strip()[:2000] if isinstance(question, str) else ""
    report = {
        "result": "abstained", "scope_key": None, "snapshot_id": None, "as_of": None,
        "synthetic": True, "question": question, "facts": [], "interpretations": [],
        "limitations": [], "next_checks": [], "evidence": [],
    }
    if not isinstance(context, Mapping):
        _limited(report, "invalid_context")
        return report
    market = context.get("market")
    instrument = context.get("instrument")
    if not isinstance(market, str) or market not in _MARKETS or not isinstance(instrument, Mapping):
        _limited(report, "unsupported_scope")
        return report
    instrument_id, venue = instrument.get("id"), instrument.get("venue")
    inst_type, quote, kind = _MARKETS[market]
    if (not _identifier(instrument_id) or not _identifier(venue) or instrument.get("market") != market
            or instrument.get("instrument_type") != inst_type or instrument.get("quote_currency") != quote
            or (market == "BTC" and instrument_id != "BTC-USDT")):
        _limited(report, "unsupported_scope")
        return report
    snapshot_id, as_of = context.get("snapshot_id"), _instant(context.get("as_of"))
    status = context.get("status")
    facts, sources = context.get("facts"), context.get("evidence")
    if (context.get("schema_version") != "0.1" or context.get("synthetic") is not True
            or instrument.get("synthetic") is not True or not _identifier(snapshot_id) or as_of is None
            or status not in ("ready", "partial", "not_available") or not isinstance(facts, list)
            or not isinstance(sources, list) or len(facts) > 512 or len(sources) > 512):
        _limited(report, "invalid_context")
        return report
    report["snapshot_id"] = snapshot_id
    report["as_of"] = context["as_of"]
    report["scope_key"] = f"{market}:{venue}:{inst_type}:{instrument_id}:{quote}"
    normalized = _rule_question(question)
    if any(term in normalized for term in _RECOMMENDATION):
        _limited(report, "unsupported_request")
        _check(report, "可以改问这份快照里有哪些已核实事实、尚存疑点和原始出处。")
        return report
    other_markets = ("btc", "比特币", "加密货币", "以太坊", "eth") if market == "CN_A" else ("a股", "沪深", "以太坊", "eth")
    if any(term in normalized for term in other_markets):
        _limited(report, "scope_mismatch")
        _check(report, "先选择对应市场和标的；当前规则不做跨市场解释。")
        return report
    if not normalized or (not any(term in normalized for term in _TERMS[market] + _GENERIC)
                           and instrument_id.casefold() not in normalized):
        _limited(report, "unsupported_question")
    if status == "not_available":
        _limited(report, "missing_evidence")
        _check(report, "调整研究截止时间或选择有有效样例证据的标的。")
        return report
    coverage = context.get("coverage")
    complete_coverage = (isinstance(coverage, Mapping) and type(coverage.get("expected")) is int
                         and type(coverage.get("eligible")) is int
                         and 0 < coverage["expected"] == coverage["eligible"] == len(sources))
    partial = status != "ready" or not complete_coverage
    if partial:
        _limited(report, "snapshot_incomplete")
    scope = {"market": market, "instrument_id": instrument_id, "venue": venue,
             "instrument_type": inst_type, "quote_currency": quote}
    if any(not _in_scope(row, scope) for row in (*sources, *facts)):
        _limited(report, "scope_mismatch")
        return report
    duplicate = Counter(e["id"] for e in sources if _identifier(e.get("id")))
    evidence = {}
    for source in sources:
        eid = source.get("id")
        av, eff, observed = (_instant(source.get(key)) for key in
                             ("available_at", "effective_available_at", "observed_at"))
        if (not _identifier(eid) or duplicate[eid] != 1 or not av or not eff or not observed
                or not av <= eff <= as_of or observed < av or source.get("synthetic") is not True
                or any(not isinstance(source.get(key), str) or not 0 < len(source[key].strip()) <= 8192
                       for key in ("source", "locator"))):
            _limited(report, "invalid_fact")
            continue
        evidence[eid] = _evidence_row(source)
    rows = []
    dup_facts = Counter(f["id"] for f in facts if _identifier(f.get("id")))
    for row in facts:
        value, fid = row.get("value"), row.get("id")
        refs = row.get("evidence_ids")
        eff = _instant(row.get("effective_available_at"))
        if (row.get("kind") != kind or row.get("synthetic") is not True
                or row.get("unit") != quote or not _identifier(fid)
                or dup_facts[fid] != 1 or not isinstance(value, str) or _NUM.fullmatch(value) is None
                or eff is None or eff > as_of or not isinstance(refs, list) or not refs
                or any(not _identifier(i) or i not in evidence for i in refs)
                or any(_instant(evidence[i]["effective_available_at"]) > eff for i in refs)):
            _limited(report, "invalid_fact")
            continue
        rows.append((row, tuple(sorted(set(refs))), Decimal(value)))
    if not rows:
        _limited(report, "missing_evidence")
    if market == "CN_A":
        _render_equity(report, rows, evidence)
    else:
        _render_btc(report, rows, evidence, partial)
    used = {i for group in ("facts", "interpretations", "next_checks")
            for item in report[group] for i in item["evidence_ids"]}
    report["evidence"] = [evidence[i] for i in sorted(used)]
    if report["facts"]:
        report["result"] = "limited" if report["limitations"] else "verified"
    return report
