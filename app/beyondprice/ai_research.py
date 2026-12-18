"""Single-asset, read-only research with frozen public evidence."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from threading import BoundedSemaphore
from uuid import uuid4

from .live import HiThinkError, LiveError, OKXPublicError
from .model_settings import ModelSettingsError


class ResearchProblem(ValueError):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


_SYMBOL = re.compile(r"(?:[0-9]{6}\.(?:SH|SZ)|BTC-USDT)")
_PROFILE = re.compile(r"(?:legacy|[0-9a-f]{32})")
_DECIMAL = re.compile(r"[0-9]{1,24}(?:\.[0-9]{1,12})?")
_CITATION = re.compile(r"\[E([0-9]{1,3})\]")
_SYSTEM = (
    "You analyze only the single selected instrument and use only supplied public observations. "
    "Answer clearly in the question's language. Label each numerical or market claim with its evidence identifier, "
    "for example [E1]. Differentiate quote reception or provider-batch time from a trade time. "
    "If supplied data cannot answer the question, state what is missing and cite the limited observation; "
    "do not invent prices, events, or sources. Do not give buy/sell instructions, personalized allocations, "
    "promises of returns, or claim access to accounts. Return plain text, not links or executable markup."
)


def _symbol(v):
    if not isinstance(v, str) or not _SYMBOL.fullmatch(v):
        raise ResearchProblem(422, "AI_RESEARCH_INVALID")
    return v


def _safe_text(v, limit):
    return (isinstance(v, str) and 0 < len(v) <= limit and bool(v.strip())
            and all(c.isprintable() or c in "\n\t" for c in v))


def _stamp(s):
    if not isinstance(s, str) or len(s) > 40:
        return None
    try:
        value = datetime.fromisoformat(s)
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError):
        pass
    return None


def _facts(live, symbol):
    btc = symbol == "BTC-USDT"
    try:
        record = live.query("btc_ticker", None) if btc else live.query("a_quote", symbol)
    except (LiveError, HiThinkError, OKXPublicError):
        raise ResearchProblem(503, "AI_RESEARCH_NO_EVIDENCE") from None
    if (not isinstance(record, dict) or record.get("synthetic") is not False
            or record.get("freshness") == "stale" or record.get("stale") is True
            or record.get("fallback") is True):
        raise ResearchProblem(503, "AI_RESEARCH_NO_EVIDENCE")
    if btc:
        valid = (record.get("instrument") == symbol and record.get("source") == "OKX_PUBLIC"
                 and record.get("product") == "SPOT" and record.get("currency") == "USDT"
                 and record.get("kind") == "ticker" and record.get("freshness") == "fresh")
        as_of = _stamp(record.get("ticker_generated_at"))
        source, currency, kind = "OKX_PUBLIC", "USDT", "ticker_generated"
        fields = (("last_price", "现货最新价"), ("open_24h", "24 小时开盘价"),
                  ("high_24h", "24 小时最高价"), ("low_24h", "24 小时最低价"))
    else:
        valid = (record.get("instrument_id") == symbol and record.get("market") == "CN_A"
                 and record.get("source") == "HiThink Financial-API" and record.get("currency") == "CNY"
                 and record.get("kind") == "quote" and record.get("quote_state") == "reported"
                 and not record.get("fallback"))
        as_of = _stamp(record.get("provider_batch_at"))
        kind = "provider_batch_not_trade"
        if not as_of:
            as_of, kind = _stamp(record.get("received_at")), "received_not_trade"
        source, currency = "HiThink Financial-API", "CNY"
        fields = (("last_price", "行情快照所报价格"),)
    if not valid or not as_of:
        raise ResearchProblem(503, "AI_RESEARCH_NO_EVIDENCE")
    result = []
    for key, label in fields:
        price = record.get(key)
        if isinstance(price, str) and _DECIMAL.fullmatch(price) and float(price) > 0:
            result.append({"id": f"E{len(result) + 1}", "label": label, "source": source,
                           "value": f"{price} {currency}", "as_of": as_of, "kind": kind})
        elif key == "last_price":
            raise ResearchProblem(503, "AI_RESEARCH_NO_EVIDENCE")
    return result


class AiResearch:
    def __init__(self, workspace: Path, live, models):
        self.db = workspace / "ai-research.sqlite3"
        self.live, self.models = live, models
        self.inflight = BoundedSemaphore(2)

    def _db(self):
        conn = sqlite3.connect(self.db, timeout=3)
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS ai_reports(id TEXT PRIMARY KEY, symbol TEXT NOT NULL, record TEXT NOT NULL)")
            conn.execute("CREATE INDEX IF NOT EXISTS ai_symbol ON ai_reports(symbol)")
            return conn
        except Exception:
            conn.close()
            raise

    def history(self, symbol):
        symbol = _symbol(symbol)
        if not self.db.exists():
            return {"items": []}
        with closing(self._db()) as conn:
            items = conn.execute("SELECT record FROM ai_reports WHERE symbol=? ORDER BY rowid DESC LIMIT 20", (symbol,))
            return {"items": [json.loads(row[0]) for row in items]}

    def recent_conversations(self):
        if not self.db.exists():
            return {"items": []}
        with closing(self._db()) as conn:
            items = conn.execute("SELECT record FROM ai_reports ORDER BY rowid DESC LIMIT 50")
            return {"items": [json.loads(row[0]) for row in items]}

    def run(self, data):
        if not isinstance(data, dict) or data.keys() != {"symbol", "profile_id", "question"}:
            raise ResearchProblem(422, "AI_RESEARCH_INVALID")
        symbol, profile, question = _symbol(data["symbol"]), data["profile_id"], data["question"]
        if not isinstance(profile, str) or not _PROFILE.fullmatch(profile) or not _safe_text(question, 500):
            raise ResearchProblem(422, "AI_RESEARCH_INVALID")
        if not self.inflight.acquire(blocking=False):
            raise ResearchProblem(429, "AI_RESEARCH_BUSY")
        try:
            # Do not query market providers or spend tokens when local retention is unavailable.
            with closing(self._db()) as conn:
                if conn.execute("SELECT count(*) FROM ai_reports").fetchone()[0] >= 2000:
                    raise ResearchProblem(409, "AI_RESEARCH_STORAGE_FULL")
            evidence = _facts(self.live, symbol)
            request_id = uuid4().hex
            prompt = json.dumps({"symbol": symbol, "question": question.strip(), "evidence": evidence},
                                ensure_ascii=False, separators=(",", ":"))
            try:
                result = self.models.generate_research(profile, [
                    {"role": "system", "content": _SYSTEM}, {"role": "user", "content": prompt},
                ], request_id)
            except ModelSettingsError:
                raise ResearchProblem(502, "AI_RESEARCH_MODEL_UNAVAILABLE") from None
            answer, model = result.get("answer"), result.get("model")
            if not _safe_text(answer, 6000) or not _safe_text(model, 160):
                raise ResearchProblem(502, "AI_RESEARCH_INVALID_RESULT")
            mentions = {"E" + num for num in _CITATION.findall(answer)}
            if not mentions or not mentions <= {fact["id"] for fact in evidence}:
                raise ResearchProblem(502, "AI_RESEARCH_INVALID_RESULT")
            row = {"id": request_id, "symbol": symbol, "question": question.strip(), "answer": answer.strip(),
                   "model": model, "created_at": datetime.now(timezone.utc).isoformat(), "evidence": evidence}
            with closing(self._db()) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute("SELECT count(*) FROM ai_reports").fetchone()[0] >= 2000:
                    raise ResearchProblem(409, "AI_RESEARCH_STORAGE_FULL")
                conn.execute("INSERT INTO ai_reports VALUES (?,?,?)", (request_id, symbol, json.dumps(row, ensure_ascii=False)))
            return {"item": row}
        finally:
            self.inflight.release()
