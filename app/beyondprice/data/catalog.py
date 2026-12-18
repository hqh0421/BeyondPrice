"""Point-in-time snapshots scoped to immutable synthetic fixtures."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
import json
import re

from .fixtures import BTC_EXPECTED_ENDS, BTC_ID, BTC_ROWS, DEFAULT_AS_OF
from .fixtures import INSTRUMENTS, RELEASE, STOCK_ID, STOCK_RELEASES

_UTC = timezone.utc
_SCOPE = ("venue", "instrument_type", "quote_currency")
_SLUGS = {STOCK_ID: "a", BTC_ID: "b"}
_IDS_BY_SLUG = {slug: key for key, slug in _SLUGS.items()}
_INPUT_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", re.ASCII)
_SNAPSHOT_ID = re.compile(r"(bp-demo-[0-9]+)-([ab])-(\d{20})-([a-f0-9]{32})", re.ASCII)


class DataError(ValueError):
    """Safe error code and message; does not echo untrusted inputs."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _parse(value):
    if not isinstance(value, str) or _INPUT_TIME.fullmatch(value) is None or value.endswith("-00:00"):
        raise DataError("INVALID_AS_OF", "截止时间必须是带明确时区的 ISO 8601 时间。")
    if value[-1] != "Z" and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
        raise DataError("INVALID_AS_OF", "截止时间的时区偏移无效。")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(_UTC)
    except (ValueError, OverflowError):
        raise DataError("INVALID_AS_OF", "截止时间无效。") from None


def _iso(at):
    return at.isoformat(timespec="microseconds" if at.microsecond else "seconds").replace("+00:00", "Z")


def normalize_cutoff(value):
    """Normalize a caller-supplied cutoff independently of today's dataset."""
    return None if value is None else _iso(_parse(value))


def _stamp(at):
    return _iso(at)[:19].replace("-", "").replace("T", "").replace(":", "") + f"{at.microsecond:06d}"


def _unstamp(s):
    return _parse(f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[8:10]}:{s[10:12]}:{s[12:14]}.{s[14:]}Z")


def list_instruments():
    """Public synthetic instruments only. Returned copies are caller-owned."""
    return [dict(value) for value in INSTRUMENTS.values()]


def _identity(instrument):
    return {
        "synthetic": True, "market": instrument["market"], "instrument_id": instrument["id"],
        **{key: instrument[key] for key in _SCOPE},
    }


def _evidence(instrument, row, *, kind, source, locator, original_text, **fields):
    available = row["effective_available_at"]
    return {
        **_identity(instrument), "id": row["id"], "kind": kind, "source": source,
        "locator": locator, "original_text": original_text, "available_at": available,
        "effective_available_at": available, "observed_at": row["observed_at"], **fields,
    }


def _stock_context(instrument, cutoff):
    # PIT means provable source availability. Later synthetic ingestion does not
    # make knowledge available before the disclosure, or rewrite a saved cutoff.
    usable = [
        row for row in STOCK_RELEASES
        if row["effective_available_at"] is not None
        and _parse(row["published_at"]) <= _parse(row["effective_available_at"]) <= cutoff
    ]
    if not usable:
        return [], [], 1, ["BEFORE_DISCLOSURE"]
    row = max(usable, key=lambda item: _parse(item["effective_available_at"]))
    data_period = {"report_period_end": "2026-09-30", "report_period_start": "2026-01-01"}
    evidence = _evidence(
        instrument, row, kind="disclosure", source="synthetic-financial-statement",
        locator="模拟披露第 1 页 · 前三季度财务简表" if not row["supersedes_id"] else "模拟更正第 1 页 · 更正表",
        original_text=row["original_text"], published_at=row["published_at"],
        supersedes_id=row["supersedes_id"], **data_period,
    )
    facts = [
        {**_identity(instrument), **data_period,
         "id": f'{row["id"]}-{suffix}', "kind": "financial_fact",
         "metric": metric, "value": row[source], "unit": "CNY", "accounting_scope": accounting_scope,
         "evidence_ids": [row["id"]], "effective_available_at": row["effective_available_at"]}
        for suffix, metric, source, accounting_scope in (
            ("profit", "net_profit_attributable", "profit", "parent_attributable"),
            ("cash", "operating_cash_flow", "cash_flow", "consolidated"),
        )
    ]
    return facts, [evidence], 1, []


def _btc_context(instrument, cutoff):
    expected = {end for end in BTC_EXPECTED_ENDS if _parse(end) <= cutoff}
    if not expected:
        return [], [], 0, ["BEFORE_WINDOW"]
    candidates = {}
    for row in BTC_ROWS:
        if any(instrument[key] != row[key] for key in _SCOPE) or row["is_closed"] is not True:
            continue
        if row["bar_end_at"] not in expected or row["effective_available_at"] is None:
            continue
        start, end = _parse(row["bar_start_at"]), _parse(row["bar_end_at"])
        if end - start != timedelta(hours=1) or not end <= _parse(row["effective_available_at"]) <= cutoff:
            continue
        candidates.setdefault(row["bar_end_at"], []).append(row)
    facts, evidence, reasons, missing = [], [], [], []
    for end in sorted(expected):
        rows = candidates.get(end, [])
        if not rows:
            missing.append(end)
            continue
        if len(rows) != 1:
            reasons.append("CONFLICTING_BARS")
            continue
        row = rows[0]
        bar = {"bar_start_at": row["bar_start_at"], "bar_end_at": end, "is_closed": True, "interval": "1h"}
        evidence.append(_evidence(
            instrument, row, kind="candle", source="synthetic-spot-candles",
            locator=f"模拟现货 K 线 · UTC {end} 收盘",
            original_text=(f"【合成原文，不是实际成交】模拟场所 BTC/USDT 现货，"
                           f"UTC {end} 收盘的 1 小时已确认收盘价为 {row['close']} USDT。"),
            **bar,
        ))
        facts.append({
            **_identity(instrument), **bar, "id": f'{row["id"]}-close', "kind": "candle",
            "metric": "close", "value": row["close"], "unit": "USDT", "evidence_ids": [row["id"]],
            "effective_available_at": row["effective_available_at"],
        })
    if missing:
        reasons.append("INCOMPLETE_WINDOW")
    return facts, evidence, len(expected), sorted(set(reasons))


def resolve_context(instrument_id, as_of=None, *, venue=None):
    """Return a deterministic PIT snapshot; no clock, provider, or mutable store."""
    if not isinstance(instrument_id, str) or instrument_id not in INSTRUMENTS:
        raise DataError("UNKNOWN_INSTRUMENT", "标的不在模拟研究目录中。")
    instrument = dict(INSTRUMENTS[instrument_id])
    if venue is not None and venue != instrument["venue"]:
        raise DataError("INVALID_SCOPE", "场所与该标的的模拟数据不匹配。")
    cutoff = _parse(DEFAULT_AS_OF if as_of is None else as_of)
    if instrument_id == STOCK_ID:
        facts, evidence, expected, reasons = _stock_context(instrument, cutoff)
    else:
        facts, evidence, expected, reasons = _btc_context(instrument, cutoff)
    context = {
        "schema_version": "0.1", "data_release": RELEASE, "synthetic": True,
        "market": instrument["market"], "instrument": instrument, "as_of": _iso(cutoff),
        "read_mode": "point_in_time", "status": "ready" if facts and not reasons else (
            "partial" if facts else "not_available"
        ),
        "insufficiency": reasons, "coverage": {"expected": expected, "eligible": len(evidence)},
        "evidence": evidence, "facts": facts,
    }
    digest = _context_digest(context)
    context["snapshot_hash"] = digest
    context["snapshot_id"] = f"{RELEASE}-{_SLUGS[instrument_id]}-{_stamp(cutoff)}-{digest[:32]}"
    return context


def _context_digest(context):
    canonical = json.dumps(context, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def validate_snapshot(context, snapshot_id, *, instrument_id=None, as_of=None):
    """Validate the stored full digest and its identifier without reading current fixtures."""
    try:
        if not isinstance(context, dict) or not isinstance(snapshot_id, str):
            raise ValueError
        body = {k: v for k, v in context.items() if k not in {"snapshot_hash", "snapshot_id"}}
        digest = _context_digest(body)
        version, slug, stamp, prefix = _SNAPSHOT_ID.fullmatch(snapshot_id).groups()
        resolved = context["instrument"]["id"]
        if (context["synthetic"] is not True or context["snapshot_id"] != snapshot_id
                or context["data_release"] != version or _SLUGS.get(resolved) != slug
                or _stamp(_parse(context["as_of"])) != stamp
                or (instrument_id is not None and resolved != instrument_id)
                or (as_of is not None and context["as_of"] != as_of)
                or not compare_digest(prefix, digest[:32])
                or not compare_digest(context["snapshot_hash"], digest)):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise DataError("FROZEN_SNAPSHOT_UNAVAILABLE", "未找到可核对的原始资料快照。") from None
    return context


def get_snapshot(snapshot_id):
    """Rebuild an exact legacy snapshot only while its original fixtures still match."""
    if isinstance(snapshot_id, str) and (match := _SNAPSHOT_ID.fullmatch(snapshot_id)):
        release, slug, timestamp, _ = match.groups()
        if release != RELEASE:
            raise DataError("UNKNOWN_SNAPSHOT", "找不到这份模拟快照。")
        try:
            context = resolve_context(_IDS_BY_SLUG[slug], _iso(_unstamp(timestamp)))
        except DataError:
            pass
        else:
            if compare_digest(context["snapshot_id"], snapshot_id):
                return context
    raise DataError("UNKNOWN_SNAPSHOT", "找不到这份模拟快照。")


def get_evidence(evidence_id, *, snapshot_id=None):
    """Return only evidence that belongs to the requested immutable snapshot."""
    if snapshot_id is not None:
        contexts = (get_snapshot(snapshot_id),)
    else:
        contexts = (resolve_context(instrument_id) for instrument_id in INSTRUMENTS)
    for context in contexts:
        for evidence in context["evidence"]:
            if evidence["id"] == evidence_id:
                return dict(evidence)
    raise DataError("UNKNOWN_EVIDENCE", "该证据不在所请求的模拟快照中。")
