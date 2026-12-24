"""Fixed, public latest-observation tools for explicitly requested index/macro topics."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import re

from .data.global_context import _META as _GLOBAL_META
from .data.ashare_public import PUBLIC_SOURCES as _PUBLIC_ASHARE_SOURCES
from .data.hithink_live import HiThinkError, SOURCE as _INDEX_SOURCE
_ALLOWED_INDEX_SOURCES = frozenset((_INDEX_SOURCE, *_PUBLIC_ASHARE_SOURCES))
from .data.index_quotes import INDEX_SYMBOLS
from .live import LiveError

_DIGITS = re.compile(r"-?[0-9]{1,32}(?:\.[0-9]{1,24})?", re.ASCII)
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_INDEX_TOPICS = {
    "000001.SH": ("上证指数", "上证综指", "上证大盘", "000001.sh", "sse composite"),
    "000300.SH": ("沪深300", "000300.sh", "csi300"),
    "399006.SZ": ("创业板指", "创业板指数", "399006.sz", "chinextindex"),
}
_MACRO = {
    "broad_usd": ("广义美元指数（美联储口径，非 DXY）", "点（2006年1月=100）"),
    "us_real_10y": ("美国10年期国债实际收益率（非名义收益率）", "%"),
    "usd_cny": ("美元兑人民币（美联储日度参考值）", "人民币/美元"),
}


def _route(question):
    original = question.casefold()
    q = re.sub(r"\s+", "", original)
    indices = {symbol for symbol, aliases in _INDEX_TOPICS.items()
               if any(alias.replace(" ", "") in q for alias in aliases)}
    # Company listing venue must not be mistaken for a request about the index.
    if q.strip("？?。") in {"创业板", "研究创业板"} or any(
            s in q for s in ("创业板行情", "创业板涨跌", "创业板走势", "创业板今天")):
        indices.add("399006.SZ")
    if q.strip("？?。") in {"上证", "研究上证"} or any(
            s in q for s in ("上证行情", "上证涨跌", "上证走势", "上证今天")):
        indices.add("000001.SH")
    if "大盘" in q and not any(word in q for word in ("大盘股", "大盘鸡")) and not indices:
        indices.update(INDEX_SYMBOLS)
    macro = set()
    if any(word in q for word in ("国际经济", "全球经济", "宏观", "globaleconomy", "macrooutlook", "macroeconom")):
        macro.update(_MACRO)
    if any(word in q for word in ("实际利率", "实际收益率", "美债", "美国国债", "treasury", "realyield")):
        macro.add("us_real_10y")
    if any(word in q for word in ("美元指数", "美元走强", "美元走弱", "美元走势", "美元涨跌", "美元强弱", "美指", "dxy", "dollarindex")):
        macro.add("broad_usd")
    if any(word in q for word in ("汇率", "美元兑人民币", "人民币兑美元", "usd/cny", "usdcny", "exchangerate")):
        macro.add("usd_cny")
    if original.strip(" ？?") == "美元":
        macro.update(("broad_usd", "usd_cny"))
    return indices, macro


def _numeric(raw, *, positive=False):
    if type(raw) is not str or len(raw) > 64 or not _DIGITS.fullmatch(raw):
        return None
    return raw if not positive or Decimal(raw) > 0 else None


def _stamp(raw):
    if type(raw) is not str or not 20 <= len(raw) <= 40:
        return None
    try:
        value = datetime.fromisoformat(raw)
        return value.astimezone(timezone.utc) if value.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _day(raw):
    if type(raw) is not str or not _DAY.fullmatch(raw):
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _row(label, source, value, as_of, kind, symbol):
    return dict(label=label, source=source, value=value, as_of=as_of, kind=kind, symbol=symbol)


def _project_macro(payload, selected, now):
    if not isinstance(payload, dict) or payload.get("scope") != "local_latest_observations":
        return []
    retrieved = _stamp(payload.get("retrieved_at"))
    rows = payload.get("series")
    if not retrieved or not now - timedelta(days=1) <= retrieved <= now + timedelta(minutes=2):
        return []
    if not isinstance(rows, list) or len(rows) > len(_MACRO):
        return []
    found = {}
    duplicate = set()
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        key = raw.get("id")
        if type(key) is not str or key not in selected:
            continue
        if key in found:
            duplicate.add(key)
        found[key] = raw
    facts = []
    for key, (label, suffix) in _MACRO.items():
        if key not in found or key in duplicate:
            continue
        raw = found[key]
        unit, source, url = _GLOBAL_META[key]
        obs = _day(raw.get("observation_date"))
        release = _day(raw.get("release_date"))
        value = _numeric(raw.get("value"), positive=key != "us_real_10y")
        if (raw.get("status") != "available" or raw.get("unit") != unit or raw.get("source") != source
                or raw.get("source_url") != url or obs is None or not value
                or not 0 <= (retrieved.date() - obs).days <= 14
                or (raw.get("release_date") is not None and not (release and obs <= release <= retrieved.date()))):
            continue
        facts.append({**_row(label, source, f"{value} {suffix}", obs.isoformat(),
                             "official_macro_observation", key), "source_url": url})
    return facts


def _project_indices(payload, selected, now):
    source = payload.get("source") if isinstance(payload, dict) else None
    if (not isinstance(payload, dict) or payload.get("market") != "CN_A_INDEX"
            or payload.get("kind") != "index_snapshot" or source not in _ALLOWED_INDEX_SOURCES
            or payload.get("synthetic") is not False or payload.get("freshness") not in ("unverified", "fresh")
            or payload.get("stale") is True or payload.get("fallback") is True):
        return []
    batch, received = (_stamp(payload.get(key)) for key in ("provider_batch_at", "received_at"))
    if (not received or not now - timedelta(days=1) <= received <= now + timedelta(minutes=2)
            or (batch is not None and not received - timedelta(days=7) <= batch <= received + timedelta(minutes=2))):
        return []
    if source == _INDEX_SOURCE and not batch:
        return []
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > len(INDEX_SYMBOLS):
        return []
    found = {}
    duplicate = set()
    for raw in items:
        if not isinstance(raw, dict):
            continue
        key = raw.get("thscode")
        if type(key) is not str or key not in selected:
            continue
        if key in found:
            duplicate.add(key)
        found[key] = raw
    stamp_dt = batch or received
    stamp = stamp_dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    facts = []
    for key, (ident, label, _, venue) in INDEX_SYMBOLS.items():
        if key not in found or key in duplicate:
            continue
        raw = found[key]
        if raw.get("id") != ident or raw.get("venue") != venue or raw.get("status") != "reported":
            continue
        price = _numeric(raw.get("last_price"), positive=True)
        if not price:
            continue
        suffix = " 点位（提供商批次，非成交时间）" if batch else " 点位（本机接收时间，非成交时间）"
        kind = "provider_batch_not_trade" if batch else "received_not_trade"
        facts.append(_row(label + suffix, source,
                          f"{price} 点", stamp, kind, key))
        change = _numeric(raw.get("price_change_ratio_pct"))
        if change:
            chg_suffix = " 涨跌幅（提供商批次，非成交时间）" if batch else " 涨跌幅（本机接收时间，非成交时间）"
            facts.append(_row(label + chg_suffix, source,
                              f"{change} %", stamp, kind, key))
    return facts


def collect_macro_evidence(question, *, global_context, index_quotes, sector_quotes=None,
                           utcnow=lambda: datetime.now(timezone.utc)):
    """Reuse fixed public services; only explicit topic matches can issue reads."""
    if type(question) is not str:
        return [], []
    indices, macro = _route(question)
    q = question.casefold()
    wants_sectors = any(w in q for w in ("板块", "行业", "轮动", "主线", "领涨", "领跌", "热点", "强弱", "大盘", "a股", "sector"))
    facts, trace = [], []
    for name, selected, service, project in (
        ("index_snapshot:CN_A_INDEX", indices, index_quotes, _project_indices),
        ("macro_context:GLOBAL", macro, getattr(global_context, "read", None), _project_macro),
    ):
        if not selected:
            continue
        if not callable(service):
            trace.append(f"{name}:provider_unavailable")
            continue
        try:
            result = service()
        except (HiThinkError, LiveError, OSError, ValueError):
            trace.append(f"{name}:unavailable")
            continue
        rows = project(result, selected, utcnow())
        trace.append(f"{name}:{'ok' if rows else 'no_evidence'}")
        facts.extend(rows)
    if wants_sectors and callable(sector_quotes):
        name = "sector_strength:CN_A"
        try:
            payload = sector_quotes()
        except (HiThinkError, LiveError, OSError, ValueError):
            trace.append(f"{name}:unavailable")
        else:
            leaders = payload.get("leaders") if isinstance(payload, dict) else None
            laggards = payload.get("laggards") if isinstance(payload, dict) else None
            stamp = _stamp(payload.get("received_at")) if isinstance(payload, dict) else None
            source = payload.get("source") if isinstance(payload, dict) else None
            if (isinstance(leaders, list) and isinstance(laggards, list) and (leaders or laggards)
                    and stamp and source in _PUBLIC_ASHARE_SOURCES and payload.get("synthetic") is False
                    and payload.get("kind") == "sectors" and payload.get("market") == "CN_A"
                    and not payload.get("fallback") and not payload.get("stale")
                    and utcnow() - timedelta(days=1) <= stamp <= utcnow() + timedelta(minutes=2)):
                facts.append(_row(
                    "行业板块强弱榜前五/后五（涨跌幅%，主力净流入 CNY）",
                    source,
                    json.dumps({"leaders": (leaders or [])[:5], "laggards": (laggards or [])[:5]},
                               ensure_ascii=False, separators=(",", ":")),
                    stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                    "sector_strength_snapshot",
                    "CN_A_SECTOR",
                ))
                trace.append(f"{name}:ok")
            else:
                trace.append(f"{name}:no_evidence")
    return [{"id": f"E{i}", **row} for i, row in enumerate(facts, 1)], trace
