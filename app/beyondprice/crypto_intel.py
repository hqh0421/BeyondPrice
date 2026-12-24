"""Pure-stdlib BTC extended market intelligence, SQLite warehouse, and 39 crypto tools.

Ported from monitor_stock_crypto sources/ (feargreed, flows, chain, cross, news),
collectors/, warehouse/, and tools/. Zero third-party dependencies.
Public OKX requests NEVER include the x-simulated-trading header.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlencode, urlsplit
import xml.etree.ElementTree as ET

from .data.ttl_cache import PUBLIC_DATA_CACHE

_TIMEOUT = 6.0
_MAX_BYTES = 1024 * 1024
_UA = "BeyondPrice/1.0"
_DATE_RE = re.compile(r"^\d{1,2} [A-Z][a-z]{2} \d{4}$")
_PAREN_RE = re.compile(r"^\(([\d.]+)\)$")
_TAG_RE = re.compile(r"<[^>]+>")


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _http_get(url: str, *, params: dict | None = None, timeout: float = _TIMEOUT) -> bytes:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise OSError(f"unsupported url: {url}")
    path = parsed.path or "/"
    qs = parsed.query
    if params:
        extra = urlencode(params)
        qs = f"{qs}&{extra}" if qs else extra
    target = f"{path}?{qs}" if qs else path
    conn = HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=timeout)
    try:
        conn.request("GET", target, headers={"User-Agent": _UA, "Accept": "*/*", "Accept-Encoding": "identity"})
        resp = conn.getresponse()
        if resp.status != 200:
            raise OSError(f"HTTP {resp.status} {parsed.hostname}")
        raw = resp.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise OSError("response too large")
        return raw
    finally:
        conn.close()


def _get_json(url: str, *, params: dict | None = None, timeout: float = _TIMEOUT):
    return json.loads(_http_get(url, params=params, timeout=timeout).decode("utf-8", errors="replace"))


def _get_text(url: str, *, timeout: float = _TIMEOUT) -> str:
    return _http_get(url, timeout=timeout).decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Public OKX V5 Extended Market Reader (Never sends x-simulated-trading!)
# ---------------------------------------------------------------------------

class OkxPublicExtended:
    BASE = "https://www.okx.com"

    def _okx_get(self, path: str, params: dict | None = None) -> list:
        payload = _get_json(f"{self.BASE}{path}", params=params)
        if not isinstance(payload, dict) or str(payload.get("code")) != "0":
            raise OSError(f"OKX public error on {path}: {payload.get('msg') if isinstance(payload, dict) else 'invalid'}")
        return list(payload.get("data") or [])

    def candles(self, inst_id: str = "BTC-USDT-SWAP", bar: str = "1H", limit: int = 300) -> list[dict]:
        rows = self._okx_get("/api/v5/market/candles", {"instId": inst_id, "bar": bar, "limit": str(min(300, max(1, int(limit))))})
        out = []
        for r in reversed(rows):
            if len(r) < 9 or str(r[8]) != "1":
                continue
            out.append({
                "ts": int(r[0]), "open": float(r[1]), "high": float(r[2]),
                "low": float(r[3]), "close": float(r[4]), "volume": float(r[5]),
            })
        return out

    def funding_rate(self, inst_id: str = "BTC-USDT-SWAP") -> dict:
        rows = self._okx_get("/api/v5/public/funding-rate", {"instId": inst_id})
        if not rows:
            return {}
        r = rows[0]
        return {"inst_id": inst_id, "rate": float(r.get("fundingRate") or 0), "next_rate": float(r.get("nextFundingRate") or 0) if r.get("nextFundingRate") else None, "ts": int(r.get("fundingTime") or 0)}

    def funding_rate_history(self, inst_id: str = "BTC-USDT-SWAP", limit: int = 100) -> list[dict]:
        rows = self._okx_get("/api/v5/public/funding-rate-history", {"instId": inst_id, "limit": str(min(100, limit))})
        return [{"ts": int(r["fundingTime"]), "rate": float(r.get("realizedRate") or r.get("fundingRate") or 0)} for r in reversed(rows) if r.get("fundingTime")]

    def open_interest(self, inst_id: str = "BTC-USDT-SWAP") -> dict:
        rows = self._okx_get("/api/v5/public/open-interest", {"instType": "SWAP", "instId": inst_id})
        if not rows:
            return {}
        r = rows[0]
        return {"inst_id": inst_id, "oi_ccy": float(r.get("oiCcy") or 0), "oi_usd": float(r.get("oiUsd") or 0), "ts": int(r.get("ts") or 0)}

    def long_short_ratio(self, scope: str = "global", ccy: str = "BTC", inst_id: str = "BTC-USDT-SWAP", period: str = "1H") -> list[dict]:
        paths = {
            "global": "/api/v5/rubik/stat/contracts/long-short-account-ratio",
            "contract": "/api/v5/rubik/stat/contracts/long-short-account-ratio-contract",
            "top_position": "/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader",
            "top_account": "/api/v5/rubik/stat/contracts/long-short-account-ratio-contract-top-trader",
        }
        if scope not in paths:
            raise ValueError(f"invalid scope: {scope}")
        params = {"period": period}
        if scope == "global":
            params["ccy"] = ccy
        else:
            params["instId"] = inst_id
        rows = self._okx_get(paths[scope], params)
        return [{"ts": int(r[0]), "ratio": float(r[1])} for r in reversed(rows[:30]) if len(r) >= 2]

    def taker_volume(self, ccy: str = "BTC", period: str = "1H") -> list[dict]:
        rows = self._okx_get("/api/v5/rubik/stat/taker-volume", {"instType": "CONTRACTS", "ccy": ccy, "period": period, "unit": "USD"})
        return [{"ts": int(r[0]), "sell_usd": float(r[1]), "buy_usd": float(r[2])} for r in reversed(rows[:30]) if len(r) >= 3]

    def mark_price(self, inst_id: str = "BTC-USDT-SWAP") -> dict:
        rows = self._okx_get("/api/v5/public/mark-price", {"instType": "SWAP", "instId": inst_id})
        if not rows:
            return {}
        return {"inst_id": inst_id, "mark_px": float(rows[0].get("markPx") or 0), "ts": int(rows[0].get("ts") or 0)}

    def books(self, inst_id: str = "BTC-USDT-SWAP", sz: int = 10) -> dict:
        rows = self._okx_get("/api/v5/market/books", {"instId": inst_id, "sz": str(min(50, sz))})
        if not rows:
            return {}
        r = rows[0]
        return {"bids": [[float(x[0]), float(x[1])] for x in (r.get("bids") or [])[:sz]],
                "asks": [[float(x[0]), float(x[1])] for x in (r.get("asks") or [])[:sz]]}

    def ticker(self, inst_id: str = "BTC-USDT-SWAP") -> dict:
        inst_type = "SWAP" if inst_id.endswith("-SWAP") else "SPOT"
        rows = self._okx_get("/api/v5/market/tickers", {"instType": inst_type, "instId": inst_id})
        match = next((r for r in rows if r.get("instId") == inst_id), None)
        if not match:
            raise OSError(f"ticker not found: {inst_id}")
        return {"inst_id": inst_id, "last": float(match.get("last") or 0), "open24h": float(match.get("open24h") or 0),
                "high24h": float(match.get("high24h") or 0), "low24h": float(match.get("low24h") or 0),
                "vol24h": float(match.get("volCcy24h") or match.get("vol24h") or 0), "ts": int(match.get("ts") or 0)}


# ---------------------------------------------------------------------------
# 5 External Intelligence Sources (Pure Stdlib)
# ---------------------------------------------------------------------------

def fetch_fear_greed(days: int = 30) -> dict:
    key = f"crypto:fng:{days}"
    cached = PUBLIC_DATA_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        data = _get_json("https://api.alternative.me/fng/", params={"limit": str(max(7, min(int(days), 365))), "date_format": "cn"})
        pts = [{"date": str(r.get("timestamp") or ""), "value": int(float(r["value"])), "label": str(r.get("value_classification") or "")}
               for r in (data.get("data") or []) if r.get("value") is not None]
        if not pts:
            return {"ok": False, "error": "empty fng"}
        pts.reverse()
        vals = [p["value"] for p in pts]
        out = {"ok": True, "latest": pts[-1], "avg7": round(sum(vals[-7:]) / min(7, len(vals)), 1),
               "avg30": round(sum(vals[-30:]) / min(30, len(vals)), 1), "tail": pts[-14:]}
        PUBLIC_DATA_CACHE.set(key, out, "sectors")
        return out
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"ok": False, "error": str(exc)[:120]}


def fetch_capital_flows() -> dict:
    cached = PUBLIC_DATA_CACHE.get("crypto:flows")
    if cached is not None:
        return cached
    stable = {"ok": False}
    etf = {"ok": False}
    try:
        d = _get_json("https://stablecoins.llama.fi/stablecoins", params={"includePrices": "false"})
        assets = d.get("peggedAssets") or []
        rows = []
        total = 0.0
        for a in assets:
            usd = float(((a.get("circulating") or {}).get("peggedUSD")) or 0)
            if usd > 0:
                rows.append({"symbol": str(a.get("symbol") or "?"), "usd_b": round(usd / 1e9, 2)})
                total += usd
        rows.sort(key=lambda x: -x["usd_b"])
        if total > 0:
            stable = {"ok": True, "total_usd_b": round(total / 1e9, 2), "top": rows[:6]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        stable["error"] = str(exc)[:120]
    try:
        html = _get_text("https://www.farside.co.uk/btc/")
        out_rows = []
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
            cells = [re.sub(r"<[^>]+>|&nbsp;", " ", c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
            cells = [re.sub(r"\s+", " ", c.replace(",", "")).strip() for c in cells]
            if not cells or not _DATE_RE.match(cells[0]) or cells[-1] in ("", "-"):
                continue
            raw_t = cells[-1]
            neg = bool(_PAREN_RE.match(raw_t))
            num = float(_PAREN_RE.sub(r"\1", raw_t).strip("() "))
            out_rows.append({"date": cells[0], "total_musd": -num if neg else num})
        if out_rows:
            etf = {"ok": True, "days": out_rows[-7:]}
    except (OSError, ValueError) as exc:
        etf["error"] = str(exc)[:120]
    res = {"ok": stable["ok"] or etf["ok"], "stablecoins": stable, "btc_etf": etf, "retrieved_at": _utc_iso()}
    if res["ok"]:
        PUBLIC_DATA_CACHE.set("crypto:flows", res, "money_flow")
    return res


def fetch_onchain_metrics() -> dict:
    cached = PUBLIC_DATA_CACHE.get("crypto:onchain")
    if cached is not None:
        return cached
    out: dict = {"ok": False, "charts": {}, "fees": {}, "errors": []}
    for key, path, label in (("hashrate", "hash-rate", "算力"), ("tx_count", "n-transactions", "日交易数"), ("addresses", "n-unique-addresses", "活跃地址")):
        try:
            d = _get_json(f"https://api.blockchain.info/charts/{path}", params={"timespan": "8days", "format": "json"})
            vals = [v["y"] for v in (d.get("values") or []) if isinstance(v.get("y"), (int, float))]
            if vals:
                out["charts"][key] = {"label": label, "latest": round(float(vals[-1]), 2), "prev": round(float(vals[-2]), 2) if len(vals) >= 2 else None}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            out["errors"].append(f"{label}: {exc}")
    try:
        fees = _get_json("https://mempool.space/api/v1/fees/recommended")
        if isinstance(fees, dict):
            out["fees"] = {k: int(v) for k, v in fees.items() if isinstance(v, (int, float))}
    except (OSError, ValueError, TypeError) as exc:
        out["errors"].append(f"mempool: {exc}")
    out["ok"] = bool(out["charts"] or out["fees"])
    out["retrieved_at"] = _utc_iso()
    if out["ok"]:
        PUBLIC_DATA_CACHE.set("crypto:onchain", out, "money_flow")
    return out


def fetch_cross_exchange(okx_last: float | None = None) -> dict:
    venues = {}
    errors = []
    for name, url, extractor in (
        ("Coinbase", "https://api.coinbase.com/v2/prices/BTC-USD/spot", lambda d: float(d["data"]["amount"])),
        ("Kraken", "https://api.kraken.com/0/public/Ticker?pair=XBTUSD", lambda d: float(next(iter(d["result"].values()))["c"][0])),
        ("Bitstamp", "https://www.bitstamp.net/api/v2/ticker/btcusd/", lambda d: float(d["last"])),
    ):
        try:
            px = extractor(_get_json(url, timeout=4.5))
            bps = round((px / okx_last - 1.0) * 1e4, 2) if okx_last else None
            venues[name] = {"price": px, "premium_bps": bps}
        except (OSError, ValueError, KeyError, TypeError, StopIteration) as exc:
            errors.append(f"{name}: {str(exc)[:80]}")
    return {"ok": bool(venues), "venues": venues, "errors": errors, "retrieved_at": _utc_iso()}


def fetch_crypto_news(per_feed: int = 4) -> dict:
    cached = PUBLIC_DATA_CACHE.get("crypto:news")
    if cached is not None:
        return cached
    feeds = {
        "美联储": "https://www.federalreserve.gov/feeds/press_all.xml",
        "Cointelegraph": "https://cointelegraph.com/rss",
        "The Block": "https://www.theblock.co/rss.xml",
    }
    out = {}
    for name, url in feeds.items():
        try:
            root = ET.fromstring(_get_text(url, timeout=5.0).strip().encode("utf-8"))
            items = []
            for node in root.findall(".//item")[:per_feed]:
                title = _TAG_RE.sub("", node.findtext("title") or "").strip()
                if title:
                    items.append({"title": title, "link": (node.findtext("link") or "").strip(), "date": (node.findtext("pubDate") or "").strip()})
            out[name] = {"items": items, "error": ""}
        except (OSError, ET.ParseError, ValueError) as exc:
            out[name] = {"items": [], "error": str(exc)[:80]}
    res = {"ok": any(v["items"] for v in out.values()), "feeds": out, "retrieved_at": _utc_iso()}
    if res["ok"]:
        PUBLIC_DATA_CACHE.set("crypto:news", res, "notices")
    return res


# ---------------------------------------------------------------------------
# Local SQLite Warehouse (crypto.sqlite3 wh_* tables)
# ---------------------------------------------------------------------------

class CryptoWarehouse:
    def __init__(self, workspace_dir: Path):
        self.db_path = Path(workspace_dir) / "crypto.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.okx = OkxPublicExtended()
        self._init_db()

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=5)

    def _init_db(self) -> None:
        with closing(self._db()) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS wh_candles (
                    inst_id TEXT NOT NULL, bar TEXT NOT NULL, ts INTEGER NOT NULL,
                    open REAL, high REAL, low REAL, close REAL, volume REAL,
                    PRIMARY KEY (inst_id, bar, ts)
                );
                CREATE TABLE IF NOT EXISTS wh_funding (
                    inst_id TEXT NOT NULL, ts INTEGER NOT NULL, rate REAL NOT NULL,
                    PRIMARY KEY (inst_id, ts)
                );
                CREATE TABLE IF NOT EXISTS wh_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
                    ts INTEGER NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS wh_fng (
                    day TEXT PRIMARY KEY, value INTEGER NOT NULL, label TEXT NOT NULL
                );
            """)

    def collect_snapshot(self, bars: tuple[str, ...] = ("15m", "1H", "4H", "1D")) -> dict:
        now_ms = int(time.time() * 1000)
        summary: dict = {"ok": True, "candles": {}, "errors": []}
        with closing(self._db()) as conn, conn:
            for bar in bars:
                try:
                    rows = self.okx.candles("BTC-USDT-SWAP", bar, 120)
                    conn.executemany("INSERT OR REPLACE INTO wh_candles VALUES (?,?,?,?,?,?,?,?)",
                                     [("BTC-USDT-SWAP", bar, r["ts"], r["open"], r["high"], r["low"], r["close"], r["volume"]) for r in rows])
                    summary["candles"][bar] = len(rows)
                except OSError as exc:
                    summary["errors"].append(f"candles:{bar}: {exc}")
            try:
                fr = self.okx.funding_rate_history("BTC-USDT-SWAP", 50)
                conn.executemany("INSERT OR REPLACE INTO wh_funding VALUES (?,?,?)",
                                 [("BTC-USDT-SWAP", r["ts"], r["rate"]) for r in fr])
                summary["funding"] = len(fr)
            except OSError as exc:
                summary["errors"].append(f"funding: {exc}")
            for kind, fn in (
                ("oi", lambda: self.okx.open_interest("BTC-USDT-SWAP")),
                ("ls_global", lambda: self.okx.long_short_ratio("global")),
                ("taker_vol", lambda: self.okx.taker_volume()),
            ):
                try:
                    data = fn()
                    conn.execute("INSERT INTO wh_snapshots(kind, ts, payload) VALUES (?,?,?)",
                                 (kind, now_ms, json.dumps(data, ensure_ascii=False)))
                    summary[kind] = "ok"
                except OSError as exc:
                    summary["errors"].append(f"{kind}: {exc}")
        fng = fetch_fear_greed(30)
        if fng.get("ok"):
            with closing(self._db()) as conn, conn:
                conn.executemany("INSERT OR REPLACE INTO wh_fng VALUES (?,?,?)",
                                 [(p["date"], p["value"], p["label"]) for p in fng.get("tail") or []])
            summary["fng"] = fng["latest"]
        return summary

    def get_bars(self, bar: str = "1H", inst_id: str = "BTC-USDT-SWAP", limit: int = 300) -> list[dict]:
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT ts, open, high, low, close, volume FROM wh_candles "
                "WHERE inst_id=? AND bar=? ORDER BY ts DESC LIMIT ?", (inst_id, bar, int(limit)),
            ).fetchall()
        return [{"ts": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]} for r in reversed(rows)]

    def latest_fng(self) -> float | None:
        with closing(self._db()) as conn:
            row = conn.execute("SELECT value FROM wh_fng ORDER BY day DESC LIMIT 1").fetchone()
        return float(row[0]) if row else None

    def latest_funding(self) -> float | None:
        with closing(self._db()) as conn:
            row = conn.execute("SELECT rate FROM wh_funding ORDER BY ts DESC LIMIT 1").fetchone()
        return float(row[0]) if row else None

    def board(self) -> dict:
        with closing(self._db()) as conn:
            counts = {bar: cnt for bar, cnt in conn.execute("SELECT bar, COUNT(*) FROM wh_candles GROUP BY bar")}
            f_cnt = conn.execute("SELECT COUNT(*) FROM wh_funding").fetchone()[0]
            s_cnt = conn.execute("SELECT COUNT(*) FROM wh_snapshots").fetchone()[0]
        return {
            "ok": True,
            "warehouse": {"candle_counts": counts, "funding_rows": f_cnt, "snapshot_rows": s_cnt,
                          "latest_fng": self.latest_fng(), "latest_funding": self.latest_funding()},
            "intel": {
                "fng": fetch_fear_greed(14),
                "flows": fetch_capital_flows(),
                "onchain": fetch_onchain_metrics(),
                "cross": fetch_cross_exchange(),
                "news": fetch_crypto_news(3),
            },
        }


# ---------------------------------------------------------------------------
# 39 Crypto Tool Registry (38 Read-Only + propose_strategy)
# ---------------------------------------------------------------------------

CRYPTO_TOOLS: dict[str, str] = {
    "btc_ticker": "OKX 现货与永续实时行情", "btc_candles_15m": "BTC 15分钟K线",
    "btc_candles_1h": "BTC 1小时K线", "btc_candles_4h": "BTC 4小时K线", "btc_candles_1d": "BTC 日K线",
    "btc_funding_rate": "BTC 永续资金费率", "btc_funding_history": "BTC 资金费率历史",
    "btc_open_interest": "BTC 永续持仓量", "btc_mark_price": "BTC 标记价格",
    "btc_orderbook": "BTC 盘口深度", "btc_trades": "BTC 最近逐笔成交",
    "btc_ls_global": "全市场多空账户比", "btc_ls_contract": "合约多空比",
    "btc_ls_top_position": "大户持仓多空比", "btc_ls_top_account": "大户账户多空比",
    "btc_taker_volume": "主动买卖量", "btc_margin_loan_ratio": "杠杆借贷比",
    "btc_premium_history": "合约溢价指数历史", "btc_opt_summary": "期权市场摘要",
    "btc_insurance_fund": "永续保险基金", "btc_announcements": "OKX 官方公告",
    "ext_fear_greed": "恐惧与贪婪指数", "ext_stablecoins": "全网稳定币流通量",
    "ext_btc_etf_flows": "BTC 现货 ETF 净流入", "ext_onchain_charts": "链上算力/活跃地址/交易数",
    "ext_mempool_fees": "内存池推荐费率", "ext_cross_exchange": "跨所价差(bps)",
    "ext_binance_positioning": "Binance 合约持仓与多空比", "ext_news_rss": "美联储与加密资讯 RSS",
    "wh_candle_stats": "本地仓库 K 线覆盖统计", "wh_funding_stats": "本地资金费率历史统计",
    "wh_snapshot_latest": "本地衍生品快照", "evo_list_candidates": "进化池候选策略列表",
    "evo_shadow_status": "前向影子账本状态", "evo_gear_status": "当前主策略档位",
    "bot_demo_status": "模拟盘机器人状态", "bot_live_status": "实盘受控机器人状态",
    "bot_audit_recent": "最近审计时间线", "propose_strategy": "向策略进化池提交新候选策略",
}


def execute_crypto_tool(tool_name: str, warehouse: CryptoWarehouse, evo=None, bot=None,
                        params: dict | None = None) -> dict:
    """Dispatch any of the 39 registered BTC tools (38 read-only + propose_strategy)."""
    if tool_name not in CRYPTO_TOOLS:
        return {"ok": False, "error": f"未知加密工具: {tool_name}"}
    p = params or {}
    okx = warehouse.okx
    limit = max(1, min(int(p.get("limit") or 30), 200))
    try:
        if tool_name == "btc_ticker":
            return {"ok": True, "tool": tool_name, "data": okx.ticker(p.get("inst_id", "BTC-USDT-SWAP"))}
        if tool_name == "btc_candles_15m":
            return {"ok": True, "tool": tool_name, "data": okx.candles("BTC-USDT-SWAP", "15m", limit)}
        if tool_name == "btc_candles_1h":
            return {"ok": True, "tool": tool_name, "data": okx.candles("BTC-USDT-SWAP", "1H", limit)}
        if tool_name == "btc_candles_4h":
            return {"ok": True, "tool": tool_name, "data": okx.candles("BTC-USDT-SWAP", "4H", limit)}
        if tool_name == "btc_candles_1d":
            return {"ok": True, "tool": tool_name, "data": okx.candles("BTC-USDT-SWAP", "1D", limit)}
        if tool_name == "btc_funding_rate":
            return {"ok": True, "tool": tool_name, "data": okx.funding_rate()}
        if tool_name == "btc_funding_history":
            return {"ok": True, "tool": tool_name, "data": okx.funding_rate_history(limit=limit)}
        if tool_name == "btc_open_interest":
            return {"ok": True, "tool": tool_name, "data": okx.open_interest()}
        if tool_name == "btc_mark_price":
            return {"ok": True, "tool": tool_name, "data": okx.mark_price()}
        if tool_name == "btc_orderbook":
            return {"ok": True, "tool": tool_name, "data": okx.books(sz=min(20, limit))}
        if tool_name == "btc_trades":
            rows = okx._okx_get("/api/v5/market/trades", {"instId": "BTC-USDT-SWAP", "limit": str(min(50, limit))})
            return {"ok": True, "tool": tool_name, "data": rows}
        if tool_name == "btc_ls_global":
            return {"ok": True, "tool": tool_name, "data": okx.long_short_ratio("global")}
        if tool_name == "btc_ls_contract":
            return {"ok": True, "tool": tool_name, "data": okx.long_short_ratio("contract")}
        if tool_name == "btc_ls_top_position":
            return {"ok": True, "tool": tool_name, "data": okx.long_short_ratio("top_position")}
        if tool_name == "btc_ls_top_account":
            return {"ok": True, "tool": tool_name, "data": okx.long_short_ratio("top_account")}
        if tool_name == "btc_taker_volume":
            return {"ok": True, "tool": tool_name, "data": okx.taker_volume()}
        if tool_name == "btc_margin_loan_ratio":
            rows = okx._okx_get("/api/v5/rubik/stat/margin/loan-ratio", {"ccy": "BTC", "period": "1H"})
            return {"ok": True, "tool": tool_name, "data": rows[:20]}
        if tool_name == "btc_premium_history":
            rows = okx._okx_get("/api/v5/public/premium-history", {"instId": "BTC-USDT-SWAP", "limit": str(min(50, limit))})
            return {"ok": True, "tool": tool_name, "data": rows}
        if tool_name == "btc_opt_summary":
            rows = okx._okx_get("/api/v5/public/opt-summary", {"uly": "BTC-USD"})
            return {"ok": True, "tool": tool_name, "data": rows[:15]}
        if tool_name == "btc_insurance_fund":
            rows = okx._okx_get("/api/v5/public/insurance-fund", {"instType": "SWAP", "uly": "BTC-USD"})
            return {"ok": True, "tool": tool_name, "data": rows[:5]}
        if tool_name == "btc_announcements":
            rows = okx._okx_get("/api/v5/support/announcements", {"annType": "announcements-trading-updates"})
            return {"ok": True, "tool": tool_name, "data": rows[:10]}
        if tool_name == "ext_fear_greed":
            return {"ok": True, "tool": tool_name, "data": fetch_fear_greed(int(p.get("days") or 30))}
        if tool_name == "ext_stablecoins":
            return {"ok": True, "tool": tool_name, "data": fetch_capital_flows().get("stablecoins")}
        if tool_name == "ext_btc_etf_flows":
            return {"ok": True, "tool": tool_name, "data": fetch_capital_flows().get("btc_etf")}
        if tool_name == "ext_onchain_charts":
            return {"ok": True, "tool": tool_name, "data": fetch_onchain_metrics().get("charts")}
        if tool_name == "ext_mempool_fees":
            return {"ok": True, "tool": tool_name, "data": fetch_onchain_metrics().get("fees")}
        if tool_name == "ext_cross_exchange":
            return {"ok": True, "tool": tool_name, "data": fetch_cross_exchange()}
        if tool_name == "ext_binance_positioning":
            oi = _get_json("https://fapi.binance.com/fapi/v1/openInterest", params={"symbol": "BTCUSDT"}, timeout=4.5)
            ls = _get_json("https://fapi.binance.com/futures/data/globalLongShortAccountRatio", params={"symbol": "BTCUSDT", "period": "1h", "limit": "5"}, timeout=4.5)
            return {"ok": True, "tool": tool_name, "data": {"open_interest": oi, "long_short": ls}}
        if tool_name == "ext_news_rss":
            return {"ok": True, "tool": tool_name, "data": fetch_crypto_news(4)}
        if tool_name == "wh_candle_stats":
            with closing(warehouse._db()) as conn:
                counts = {bar: cnt for bar, cnt in conn.execute("SELECT bar, COUNT(*) FROM wh_candles GROUP BY bar")}
            return {"ok": True, "tool": tool_name, "data": {"candle_counts": counts}}
        if tool_name == "wh_funding_stats":
            with closing(warehouse._db()) as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM wh_funding").fetchone()[0]
            return {"ok": True, "tool": tool_name, "data": {"funding_rows": cnt, "latest": warehouse.latest_funding()}}
        if tool_name == "wh_snapshot_latest":
            with closing(warehouse._db()) as conn:
                rows = conn.execute("SELECT kind, ts, payload FROM wh_snapshots ORDER BY id DESC LIMIT 10").fetchall()
            return {"ok": True, "tool": tool_name, "data": [{"kind": r[0], "ts": r[1], "payload": json.loads(r[2])} for r in rows]}
        if tool_name == "evo_list_candidates":
            return {"ok": True, "tool": tool_name, "data": evo.overview().get("candidates", []) if evo else []}
        if tool_name == "evo_shadow_status":
            return {"ok": True, "tool": tool_name, "data": evo.overview().get("shadows", []) if evo else []}
        if tool_name == "evo_gear_status":
            return {"ok": True, "tool": tool_name, "data": evo.overview().get("gears", {}) if evo else {}}
        if tool_name == "bot_demo_status":
            return {"ok": True, "tool": tool_name, "data": bot.status().get("demo") if bot else {}}
        if tool_name == "bot_live_status":
            return {"ok": True, "tool": tool_name, "data": bot.status().get("live") if bot else {}}
        if tool_name == "bot_audit_recent":
            return {"ok": True, "tool": tool_name, "data": bot.audit.recent(20) if bot else []}
        if tool_name == "propose_strategy":
            if not evo:
                return {"ok": False, "error": "进化池未初始化"}
            return {"ok": True, "tool": tool_name, "data": evo.propose(p)}
    except Exception as exc:
        return {"ok": False, "tool": tool_name, "error": str(exc)[:180]}
    return {"ok": False, "tool": tool_name, "error": "未实现工具"}
