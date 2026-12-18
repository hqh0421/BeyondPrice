"""Deterministic report for a caller-supplied local pack; never fetch sources."""
from decimal import Decimal, ROUND_HALF_UP

from .local_pack import evidence_as_of

TRUST = "USER_SUPPLIED_UNVERIFIED"


def preview_report(pack):
    # File statements can only be read up to their marked availability; this
    # is not the current time and does not independently validate the source.
    as_of = max(row["available_at"] for row in pack["rows"])
    snapshot = evidence_as_of(pack, as_of)
    summary = []
    limitations = ["这些内容来自你选择的本机文件，未与交易所、公告原件或行情服务核验。"]
    evidence = []

    def add(label, value):
        summary.append({"label": label, "value": str(value)})

    if pack["market"] == "CN_A":
        rows = snapshot["rows"]
        if not rows:
            limitations.append("当前时点找不到可用的财报条目。")
        else:
            latest_period = max(row["period_end"] for row in rows)
            eligible = [row for row in rows if row["period_end"] == latest_period]
            if len(eligible) != 1:
                limitations.append("同一报告期存在多个不同条目，无法自动选定适用版本。")
            else:
                row = eligible[0]
                add("报告期末", latest_period)
                add("归母净利润（元）", row["net_profit_cny"])
                add("经营活动现金流量净额（元）", row["operating_cash_flow_cny"])
                evidence.append({"label": row["source_title"], "locator": row["locator"], "excerpt": row["excerpt"]})
                net, cash = Decimal(row["net_profit_cny"]), Decimal(row["operating_cash_flow_cny"])
                relation = "等于" if net == cash else ("低于" if cash < net else "高于")
                add("同一期比较", "经营现金流量净额" + relation + "归母净利润")
                limitations.append("两项核算口径不同，不能把比较结果解释为回款率，也不能据此给出买卖建议。")
    else:
        rows = sorted(snapshot["rows"], key=lambda row: row["end_at"])
        if not rows:
            limitations.append("没有符合范围、已闭合且标注可用的 1 小时现货 K 线。")
        else:
            add("可用已闭合 K 线", len(rows))
            add("文件末段收盘", rows[-1]["close"] + " USDT")
            gaps = snapshot.get("gaps", [])
            if gaps:
                limitations.append("文件中存在时段缺口，不计算窗口涨跌。不会拿其他场所或其他产品来补。")
                for before, after in gaps[:5]:
                    limitations.append(f"缺口：{before} 至 {after}")
            elif len(rows) > 1:
                first, last = Decimal(rows[0]["close"]), Decimal(rows[-1]["close"])
                pct = ((last-first)/first*100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                add("文件窗口首尾收盘变化", f"{pct:.2f}%")
            else:
                limitations.append("仅一条记录，无法计算区间比较。")
            for row in (rows[:1] + rows[-1:] if len(rows) > 1 else rows):
                evidence.append({"label": f'{pack["venue"]} · BTC-USDT 现货', "locator": row["end_at"],
                                 "excerpt": f'文件记录：1 小时收盘 {row["close"]} USDT；数据标注可用时间 {row["available_at"]}。'})
            limitations.append("这里不是实时行情；文件窗口也不能代表全市场。")

    return {"trust": TRUST, "pack_hash": pack["pack_hash"],
            "market": pack["market"], "symbol": pack["symbol"], "venue": pack["venue"],
            "currency": pack["currency"], "as_of": as_of,
            "summary": summary, "limitations": limitations, "evidence": evidence}
