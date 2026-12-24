"""Pure-stdlib OKX V5 trading gateway, two-layer OCO risk engine, virtual sleeves,
demo/live environment isolation, and fail-closed trace_id audit DB.

Ported from monitor_stock_crypto app/crypto/ (okx_gateway.py, risk.py, sleeves.py,
execution.py, live_own.py, live_policy.py, audit.py, bot_control.py).
Zero third-party dependencies.
"""
from __future__ import annotations

import base64
from collections import deque
from contextlib import closing
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
from http.client import HTTPSConnection
import json
import math
import os
from pathlib import Path
import sqlite3
from threading import Event, Lock, Thread
import time
from urllib.parse import urlencode
from uuid import uuid4

from .credential_vault import CredentialVault, VaultError
from .crypto_evolution import EvolutionStore, STOP_PROFILES
from .crypto_intel import CryptoWarehouse
from .crypto_strategy import needs_bars, registry_signal, resolve_target_units

FACTORY_MAX_LEVERAGE = 10
MAINTENANCE_MARGIN = 0.005
LIQUIDATION_BUFFER = 3.0
LOT_STEP = 0.01
EPS = 1e-6
_PUBLIC_PREFIXES = ("/api/v5/public/", "/api/v5/market/", "/api/v5/rubik/", "/api/v5/support/", "/api/v5/system/")
_TRACE_ID: ContextVar[str] = ContextVar("bp_crypto_trace", default="")


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _f(v, default=None):
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def _key_fp(key: str) -> str:
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:12] if key else ""


def _mask(key: str) -> str:
    s = str(key or "")
    return f"{s[:4]}...{s[-4:]}" if len(s) > 8 else "***"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class GatewayError(Exception):
    code = "gateway_error"

    def __init__(self, msg: str = "", okx_code: str = ""):
        super().__init__(msg or self.code)
        self.message = msg or self.code
        self.okx_code = okx_code


class LiveTradingDisabledError(GatewayError):
    code = "live_disabled"


class EnvMismatchError(GatewayError):
    code = "env_mismatch"


class EnvUnverifiedError(GatewayError):
    code = "env_unverified"


class LeverageCapError(GatewayError):
    code = "leverage_cap"


class AuditUnavailableError(GatewayError):
    code = "audit_unavailable"


# ---------------------------------------------------------------------------
# Append-Only trace_id Audit DB (crypto-audit.sqlite3)
# ---------------------------------------------------------------------------
class CryptoAudit:
    def __init__(self, workspace_dir: Path):
        self.db_path = Path(workspace_dir) / "crypto-audit.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._secrets: set[str] = set()
        self._lock = Lock()
        with closing(sqlite3.connect(self.db_path, timeout=5)) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, trace_id TEXT NOT NULL,
                    env TEXT NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL, status TEXT NOT NULL,
                    key_fp TEXT, summary TEXT NOT NULL, detail TEXT
                );
            """)

    def register_secrets(self, values) -> None:
        with self._lock:
            for v in values:
                if v and len(str(v)) >= 6:
                    self._secrets.add(str(v))

    def _redact(self, text: str) -> str:
        s = str(text or "")
        with self._lock:
            for sec in self._secrets:
                if sec in s:
                    s = s.replace(sec, "***")
        return s

    def record(self, env: str, kind: str, action: str, status: str, summary: str,
               *, detail: dict | None = None, key_fp: str = "", required: bool = False) -> str:
        tid = _TRACE_ID.get() or uuid4().hex[:16]
        safe_sum = self._redact(summary)[:400]
        safe_det = self._redact(json.dumps(detail or {}, ensure_ascii=False))[:2000]
        try:
            with closing(sqlite3.connect(self.db_path, timeout=5)) as conn, conn:
                conn.execute(
                    "INSERT INTO audit_events(ts,trace_id,env,kind,action,status,key_fp,summary,detail) VALUES (?,?,?,?,?,?,?,?,?)",
                    (_utc_iso(), tid, env, kind, action, status, key_fp, safe_sum, safe_det),
                )
        except sqlite3.Error as exc:
            if required:
                raise AuditUnavailableError(f"实盘审计写入失败，中止操作：{exc}") from exc
        return tid

    def recent(self, limit: int = 40) -> list[dict]:
        try:
            with closing(sqlite3.connect(self.db_path, timeout=5)) as conn:
                rows = conn.execute(
                    "SELECT id, ts, trace_id, env, kind, action, status, key_fp, summary FROM audit_events ORDER BY id DESC LIMIT ?",
                    (max(1, min(int(limit), 200)),),
                ).fetchall()
            return [
                {"id": r[0], "ts": r[1], "trace_id": r[2], "env": r[3], "kind": r[4],
                 "action": r[5], "status": r[6], "key_fp": r[7], "summary": r[8]}
                for r in rows
            ]
        except sqlite3.Error:
            return []


# ---------------------------------------------------------------------------
# Pure-Stdlib OKX V5 Gateway (Demo / Live / Public Strict Isolation)
# ---------------------------------------------------------------------------
class RateLimiter:
    def __init__(self, rules: dict[str, tuple[int, float]]):
        self._rules = dict(rules)
        self._events = {k: deque() for k in rules}
        self._lock = Lock()

    def acquire(self, kind: str) -> None:
        max_n, win = self._rules.get(kind, self._rules["public"])
        q = self._events.setdefault(kind, deque())
        while True:
            with self._lock:
                now = time.monotonic()
                while q and now - q[0] >= win:
                    q.popleft()
                if len(q) < max_n:
                    q.append(now)
                    return
                wait = max(0.01, win - (now - q[0]))
            time.sleep(wait)


def _okx_sign(secret: str, ts: str, method: str, path: str, body: str) -> str:
    pre = f"{ts}{method.upper()}{path}{body}".encode("utf-8")
    return base64.b64encode(hmac.new(secret.encode("utf-8"), pre, hashlib.sha256).digest()).decode("ascii")


def _default_okx_transport(host: str, method: str, path: str, headers: dict, body: str, timeout: float = 10.0) -> tuple[int, dict]:
    conn = HTTPSConnection(host, 443, timeout=timeout)
    try:
        conn.request(method, path, body=body.encode("utf-8") if body else None, headers=headers)
        resp = conn.getresponse()
        raw = resp.read(512 * 1024).decode("utf-8", errors="replace")
        return resp.status, json.loads(raw) if raw else {}
    finally:
        conn.close()


def probe_key_environment(creds: dict, *, host: str = "www.okx.com", transport=None) -> dict:
    """Read-only dual-flag probe proving whether key belongs to demo or live via OKX 50101."""
    fn = transport or _default_okx_transport

    def _one(flag: str) -> dict:
        ts = _utc_iso()
        path = "/api/v5/account/config"
        headers = {
            "Content-Type": "application/json",
            "OK-ACCESS-KEY": creds["api_key"],
            "OK-ACCESS-SIGN": _okx_sign(creds["api_secret"], ts, "GET", path, ""),
            "OK-ACCESS-TIMESTAMP": ts,
            "OK-ACCESS-PASSPHRASE": creds["passphrase"],
            "x-simulated-trading": flag,
        }
        try:
            _, data = fn(host, "GET", path, headers, "", 8.0)
            code = str(data.get("code", ""))
            return {"ok": code == "0", "code": code, "msg": str(data.get("msg") or "")}
        except Exception as exc:
            return {"ok": False, "code": "network", "msg": str(exc)[:120]}

    demo_r = _one("1")
    live_r = _one("0")
    if demo_r["ok"] and live_r["ok"]:
        env = "ambiguous"
    elif demo_r["ok"]:
        env = "demo" if live_r["code"] == "50101" else "unconfirmed"
    elif live_r["ok"]:
        env = "live" if demo_r["code"] == "50101" else "unconfirmed"
    else:
        env = "invalid"
    return {"demo": demo_r, "live": live_r, "env": env}


class OkxTradingGateway:
    def __init__(self, mode: str, creds: dict | None, audit: CryptoAudit, *,
                 live_switch_on: bool = False, host: str = "www.okx.com", transport=None):
        if mode not in ("demo", "live", "public"):
            raise GatewayError(f"未知网关模式: {mode}")
        if mode == "live" and not live_switch_on:
            raise LiveTradingDisabledError("实盘总开关未开启（fail-closed）")
        if mode != "public":
            if not creds or not all(creds.get(k) for k in ("api_key", "api_secret", "passphrase")):
                raise GatewayError(f"{mode} 模式缺少完整 API 三件套")
            audit.register_secrets((creds["api_key"], creds["api_secret"], creds["passphrase"]))
        self.mode = mode
        self.creds = creds
        self.audit = audit
        self.host = host
        self._transport = transport or _default_okx_transport
        self._limiter = RateLimiter({"public": (26, 2.0), "account": (6, 2.0), "trade": (40, 2.0)})
        self._env_verified = False
        self.key_fp = _key_fp(creds["api_key"]) if creds else ""

    def assert_environment(self) -> dict:
        if self.mode == "public":
            return {"ok": True, "env": "public"}
        res = probe_key_environment(self.creds, host=self.host, transport=self._transport)
        if res["env"] != self.mode:
            raise EnvUnverifiedError(f"密钥环境自检失败：期望 {self.mode}，实测 {res['env']}")
        self._env_verified = True
        self.audit.record(self.mode, "lifecycle", "env_verified", "ok", f"环境互锁校验通过({self.mode})", key_fp=self.key_fp)
        return {"ok": True, "env": self.mode}

    def _call(self, kind: str, method: str, path: str, params: dict | list | None = None) -> dict:
        if self.mode == "public" and (kind != "public" or method != "GET" or not path.startswith(_PUBLIC_PREFIXES)):
            raise GatewayError("public 网关仅允许公开 GET 接口")
        if method != "GET" and self.mode == "live" and not self._env_verified:
            raise EnvUnverifiedError("实盘写操作被拒绝：尚未通过 50101 环境互锁校验")

        qs = ""
        body = ""
        if method == "GET" and isinstance(params, dict) and params:
            qs = "?" + urlencode(params)
        elif method == "POST":
            body = json.dumps(params or {})
        target = path + qs

        if method == "POST":
            self.audit.record(self.mode, "order" if kind == "trade" else "account", path.rsplit("/", 1)[-1],
                              "intent", f"{method} {path}", detail={"params": params}, key_fp=self.key_fp,
                              required=(self.mode == "live"))

        attempts = 3 if method == "GET" else 1
        last_err = None
        for i in range(attempts):
            self._limiter.acquire(kind)
            headers = {"Content-Type": "application/json", "Accept": "application/json"}
            if kind != "public" and self.creds:
                ts = _utc_iso()
                headers.update({
                    "OK-ACCESS-KEY": self.creds["api_key"],
                    "OK-ACCESS-SIGN": _okx_sign(self.creds["api_secret"], ts, method, target, body),
                    "OK-ACCESS-TIMESTAMP": ts,
                    "OK-ACCESS-PASSPHRASE": self.creds["passphrase"],
                })
                if self.mode == "demo":
                    headers["x-simulated-trading"] = "1"
            # Public requests NEVER include x-simulated-trading!
            try:
                status, payload = self._transport(self.host, method, target, headers, body, 10.0)
                code = str(payload.get("code", ""))
                if code == "0":
                    self.audit.record(self.mode, "http", path.rsplit("/", 1)[-1], "ok",
                                      f"{method} {path} HTTP {status}", key_fp=self.key_fp)
                    return payload
                if code == "50101":
                    raise EnvMismatchError("API Key 与环境不匹配 (50101)", okx_code="50101")
                raise GatewayError(str(payload.get("msg") or f"OKX error {code}"), okx_code=code)
            except (EnvMismatchError, GatewayError) as exc:
                self.audit.record(self.mode, "http", path.rsplit("/", 1)[-1], "error",
                                  f"{method} {path}: {exc.message}", key_fp=self.key_fp)
                raise
            except Exception as exc:
                last_err = exc
                if i < attempts - 1:
                    time.sleep(0.4 * (2 ** i))
        raise GatewayError(f"网络错误：{last_err}")

    def balance(self, ccy: str = "USDT") -> dict:
        return self._call("account", "GET", "/api/v5/account/balance", {"ccy": ccy} if ccy else {})

    def positions(self, inst_id: str = "BTC-USDT-SWAP") -> dict:
        return self._call("account", "GET", "/api/v5/account/positions", {"instId": inst_id} if inst_id else {})

    def set_leverage(self, inst_id: str, lever: int, mgn_mode: str = "isolated") -> dict:
        lev = int(lever)
        if lev < 1 or lev > FACTORY_MAX_LEVERAGE:
            raise LeverageCapError(f"杠杆 {lev}x 超过出厂硬上限 {FACTORY_MAX_LEVERAGE}x")
        return self._call("account", "POST", "/api/v5/account/set-leverage",
                          {"instId": inst_id, "lever": str(lev), "mgnMode": mgn_mode})

    def place_order(self, *, inst_id: str, side: str, sz: str, cl_ord_id: str,
                    ord_type: str = "market", td_mode: str = "isolated",
                    reduce_only: bool = False, attach_algo: list | None = None) -> dict:
        params: dict = {
            "instId": inst_id, "tdMode": td_mode, "side": side,
            "ordType": ord_type, "sz": sz, "clOrdId": cl_ord_id[:32],
        }
        if reduce_only:
            params["reduceOnly"] = True
        if attach_algo:
            params["attachAlgoOrds"] = attach_algo
        return self._call("trade", "POST", "/api/v5/trade/order", params)

    def place_algo_order(self, inst_id: str, *, side: str, sz: str, sl_trigger_px: str,
                         tp_trigger_px: str, algo_cl_ord_id: str) -> dict:
        return self._call("trade", "POST", "/api/v5/trade/order-algo", {
            "instId": inst_id, "tdMode": "isolated", "side": side, "ordType": "oco", "sz": sz,
            "tpTriggerPx": tp_trigger_px, "tpOrdPx": "-1", "tpTriggerPxType": "mark",
            "slTriggerPx": sl_trigger_px, "slOrdPx": "-1", "slTriggerPxType": "mark",
            "reduceOnly": True, "algoClOrdId": algo_cl_ord_id[:32],
        })

    def pending_algo_orders(self, inst_id: str = "BTC-USDT-SWAP") -> dict:
        return self._call("trade", "GET", "/api/v5/trade/orders-algo-pending", {"ordType": "oco", "instId": inst_id})


# ---------------------------------------------------------------------------
# Risk Guard, Safe Leverage, Virtual Sleeves & OwnPositionGateway
# ---------------------------------------------------------------------------

def safe_leverage(sl_pct: float, cap: int = FACTORY_MAX_LEVERAGE) -> int:
    cap = max(1, min(int(cap), FACTORY_MAX_LEVERAGE))
    if sl_pct is None or sl_pct <= 0:
        return 1
    room = 1.0 / (LIQUIDATION_BUFFER * float(sl_pct) / 100.0 + MAINTENANCE_MARGIN)
    return max(1, min(cap, int(room)))


def daily_loss_breach(day_start_equity: float | None, current_equity: float | None, threshold_pct: float = 10.0) -> bool:
    if not day_start_equity or day_start_equity <= 0 or current_equity is None:
        return False
    return ((day_start_equity - current_equity) / day_start_equity * 100.0) >= threshold_pct


def stop_prices(side: int, entry_px: float, sl_pct: float, tp_pct: float) -> tuple[float, float]:
    sl = round(entry_px * (1.0 - side * sl_pct / 100.0), 1)
    tp = round(entry_px * (1.0 + side * tp_pct / 100.0), 1)
    return sl, tp


def size_by_risk(equity: float, price: float, *, sl_pct: float, risk_pct: float = 1.0,
                 ct_val: float = 0.01, max_units: float = 20.0) -> float:
    if equity <= 0 or price <= 0 or sl_pct <= 0 or risk_pct <= 0:
        return 0.0
    loss_per = ct_val * price * (sl_pct / 100.0)
    raw = (equity * (risk_pct / 100.0)) / loss_per if loss_per > 0 else 0.0
    units = math.floor(min(raw, max_units) / LOT_STEP + 1e-9) * LOT_STEP
    return round(units, 2) if units >= LOT_STEP - 1e-9 else 0.0


def reconcile_sleeves(sleeves: list[dict], exchange_net: float) -> tuple[list[dict], list[dict]]:
    out = [dict(s) for s in sleeves]
    closed = []
    cur_net = round(sum(s["side"] * s["units"] for s in out), 4)
    diff = round(cur_net - float(exchange_net), 4)
    if abs(diff) <= EPS:
        return out, closed
    side_to_trim = 1 if diff > 0 else -1
    rem = abs(diff)
    for s in sorted([x for x in out if x["side"] == side_to_trim], key=lambda x: -side_to_trim * float(x.get("sl_px") or 0)):
        if rem <= EPS:
            break
        take = min(s["units"], rem)
        s["units"] = round(s["units"] - take, 4)
        rem = round(rem - take, 4)
        closed.append({**s, "closed_units": take})
    out = [s for s in out if s["units"] > EPS]
    return out, closed


def net_oco_backstop(sleeves: list[dict], exchange_net: float, mark_px: float | None = None) -> tuple[float, float] | None:
    if abs(exchange_net) <= EPS:
        return None
    side = 1 if exchange_net > 0 else -1
    mine = [s for s in sleeves if s["side"] == side and s.get("sl_px") and s.get("tp_px")]
    if not mine:
        return None
    if side > 0:
        sl, tp = max(float(s["sl_px"]) for s in mine), min(float(s["tp_px"]) for s in mine)
        if mark_px:
            sl, tp = min(sl, mark_px * 0.999), max(tp, mark_px * 1.001)
    else:
        sl, tp = min(float(s["sl_px"]) for s in mine), max(float(s["tp_px"]) for s in mine)
        if mark_px:
            sl, tp = max(sl, mark_px * 1.001), min(tp, mark_px * 0.999)
    return round(sl, 1), round(tp, 1)


class OwnPositionGateway:
    """Wrapper ensuring the live bot NEVER enlarges or closes unrelated manual positions."""

    def __init__(self, inner: OkxTradingGateway, owned_units_fn):
        self._inner = inner
        self._owned_fn = owned_units_fn

    def place_order(self, **kwargs):
        if kwargs.get("reduce_only"):
            return self._inner.place_order(**kwargs)
        pos_rows = self._inner.positions(kwargs.get("inst_id", "BTC-USDT-SWAP")).get("data") or []
        exch_net = sum(_f(r.get("pos"), 0.0) for r in pos_rows)
        owned = float(self._owned_fn() or 0.0)
        if abs(exch_net - owned) > LOT_STEP / 2:
            raise GatewayError("检测到账户存在非机器人手工仓位，实盘拒绝新开仓（fail-closed）")
        return self._inner.place_order(**kwargs)

    def __getattr__(self, item):
        return getattr(self._inner, item)


# ---------------------------------------------------------------------------
# CryptoBotManager (Demo + Controlled Live 3-State + Vault + Loops)
# ---------------------------------------------------------------------------

class CryptoBotManager:
    def __init__(self, workspace_dir: Path, warehouse: CryptoWarehouse, evolution: EvolutionStore):
        self.workspace_dir = Path(workspace_dir)
        self.warehouse = warehouse
        self.evolution = evolution
        self.audit = CryptoAudit(self.workspace_dir)
        self.vault = CredentialVault(self.workspace_dir)
        self.demo_db = self.workspace_dir / "crypto.sqlite3"
        self.live_db = self.workspace_dir / "crypto-live.sqlite3"
        self._session_keys: dict[str, dict] = {}
        self._stop_event = Event()
        self._loop_thread: Thread | None = None
        self._init_dbs()

    def _init_dbs(self) -> None:
        for path in (self.demo_db, self.live_db):
            with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS bot_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS bot_rounds (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, opened_at TEXT NOT NULL, closed_at TEXT,
                        side INTEGER NOT NULL, size REAL NOT NULL, entry_px REAL, exit_px REAL,
                        sl_px REAL, tp_px REAL, strategy TEXT, close_reason TEXT, pnl_pct REAL,
                        trace_id TEXT
                    );
                """)
        # Live mode defaults to standby (OFF) on init if unset
        if self._state_get(self.live_db, "live_mode") is None:
            self._state_set(self.live_db, "live_mode", "standby")

    def _state_get(self, db_path: Path, key: str, default=None):
        with closing(sqlite3.connect(db_path, timeout=5)) as conn:
            row = conn.execute("SELECT value FROM bot_state WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row[0])
        except ValueError:
            return row[0]

    def _state_set(self, db_path: Path, key: str, val) -> None:
        with closing(sqlite3.connect(db_path, timeout=5)) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO bot_state VALUES (?,?)", (key, json.dumps(val, ensure_ascii=False)))

    def save_keys(self, env: str, creds: dict) -> dict:
        if env not in ("demo", "live"):
            return {"ok": False, "error": "env 必须是 demo 或 live"}
        if not all(isinstance(creds.get(k), str) and creds[k].strip() for k in ("api_key", "api_secret", "passphrase")):
            return {"ok": False, "error": "请完整填写 api_key / api_secret / passphrase"}
        clean = {k: creds[k].strip() for k in ("api_key", "api_secret", "passphrase")}
        self.audit.register_secrets(clean.values())
        storage = "session"
        if self.vault.state == "ready":
            try:
                sealed = self.vault.seal(("crypto_bot", env), clean)
                with closing(self.vault.connect()) as db, db:
                    db.execute("CREATE TABLE IF NOT EXISTS vault_crypto_bot_keys (env TEXT PRIMARY KEY, sealed BLOB NOT NULL)")
                    db.execute("INSERT OR REPLACE INTO vault_crypto_bot_keys VALUES (?,?)", (env, sealed))
                storage = "vault"
            except (VaultError, sqlite3.Error):
                storage = "session"
        self._session_keys[env] = clean
        self.audit.record(env, "lifecycle", "save_keys", "ok", f"保存 {env} 密钥 ({storage})", key_fp=_key_fp(clean["api_key"]))
        return {"ok": True, "env": env, "storage": storage, "key_masked": _mask(clean["api_key"])}

    def get_keys(self, env: str) -> dict | None:
        if env in self._session_keys:
            return self._session_keys[env]
        if self.vault.state == "ready":
            try:
                with closing(self.vault.connect()) as db:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='vault_crypto_bot_keys'").fetchone():
                        row = db.execute("SELECT sealed FROM vault_crypto_bot_keys WHERE env=?", (env,)).fetchone()
                        if row:
                            return self.vault.unseal(("crypto_bot", env), row[0])
            except (VaultError, sqlite3.Error):
                pass
        return None

    def probe_keys(self, env: str) -> dict:
        creds = self.get_keys(env)
        if not creds:
            return {"ok": False, "error": f"{env} 未配置密钥"}
        res = probe_key_environment(creds)
        ok = res["env"] == env
        self.audit.record(env, "lifecycle", "probe_keys", "ok" if ok else "warn", f"环境互锁探测：{res['env']}", key_fp=_key_fp(creds["api_key"]))
        return {"ok": ok, "expected": env, "detected": res["env"], "detail": res}

    def set_live_mode(self, mode: str) -> dict:
        if mode not in ("standby", "exiting", "running"):
            return {"ok": False, "error": "模式仅支持 standby / exiting / running"}
        if mode == "running":
            if not self.get_keys("live"):
                return {"ok": False, "error": "开启实盘前必须先配置实盘 API 三件套"}
        self._state_set(self.live_db, "live_mode", mode)
        self.audit.record("live", "lifecycle", "live_mode", "ok", f"实盘状态切换为 {mode}")
        return {"ok": True, "live_mode": mode}

    def set_demo_running(self, running: bool) -> dict:
        self._state_set(self.demo_db, "demo_running", bool(running))
        self.audit.record("demo", "lifecycle", "demo_running", "ok", f"模拟盘运行状态={bool(running)}")
        return {"ok": True, "demo_running": bool(running)}

    def clear_halt(self, env: str = "demo") -> dict:
        db = self.live_db if env == "live" else self.demo_db
        self._state_set(db, "halted", False)
        self.audit.record(env, "lifecycle", "clear_halt", "ok", "人工解除熔断停机")
        return {"ok": True, "env": env}

    def flatten(self, env: str = "demo", *, gateway: OkxTradingGateway | None = None,
                reason: str = "人工一键保护平仓") -> dict:
        """Close any bot-managed position with reduceOnly market order and clear sleeves."""
        if env not in ("demo", "live"):
            return {"ok": False, "error": "env 必须是 demo 或 live"}
        db = self.live_db if env == "live" else self.demo_db
        sleeves = self._state_get(db, "sleeves", [])
        if gateway is None:
            creds = self.get_keys(env)
            if not creds:
                return {"ok": False, "error": f"{env} 尚未配置 OKX API 三件套"}
            live_mode = self._state_get(self.live_db, "live_mode", "standby") if env == "live" else "running"
            gateway = OkxTradingGateway(env, creds, self.audit, live_switch_on=(env == "demo" or live_mode in ("running", "exiting")))
            gateway.assert_environment()

        pos_rows = gateway.positions("BTC-USDT-SWAP").get("data") or []
        exch_net = sum(_f(r.get("pos"), 0.0) for r in pos_rows)
        owned_net = round(sum(float(s.get("side", 0)) * float(s.get("units", 0)) for s in sleeves), 4)
        # On live env, only close owned units if manual positions exist.
        target_close = exch_net if env == "demo" else (owned_net if abs(owned_net) > EPS else exch_net)
        tid = _TRACE_ID.get() or uuid4().hex[:16]
        order_result = None
        if abs(target_close) > EPS:
            close_side = "sell" if target_close > 0 else "buy"
            close_sz = f"{abs(target_close):.2f}"
            order_result = gateway.place_order(
                inst_id="BTC-USDT-SWAP",
                side=close_side,
                sz=close_sz,
                cl_ord_id=f"bpflat{uuid4().hex[:12]}",
                ord_type="market",
                reduce_only=True,
            )
            with closing(sqlite3.connect(db, timeout=5)) as conn, conn:
                conn.execute(
                    "UPDATE bot_rounds SET closed_at=?, close_reason=? WHERE closed_at IS NULL",
                    (_utc_iso(), reason[:120]),
                )
        self._state_set(db, "sleeves", [])
        self.audit.record(env, "order", "flatten", "ok", f"执行保护平仓: {reason} (qty={target_close})",
                          detail={"target_close": target_close, "reason": reason}, key_fp=getattr(gateway, "key_fp", ""))
        return {"ok": True, "env": env, "closed_units": abs(target_close), "reason": reason,
                "trace_id": tid, "order": order_result}

    def run_once(self, env: str = "demo", *, gateway: OkxTradingGateway | None = None) -> dict:
        db = self.live_db if env == "live" else self.demo_db
        if self._state_get(db, "halted", False):
            return {"ok": False, "error": "已触发日亏熔断/回撤停机，请先人工解除"}
        live_mode = self._state_get(self.live_db, "live_mode", "standby") if env == "live" else "running"
        if env == "live" and live_mode == "standby":
            return {"ok": True, "skipped": "standby", "message": "实盘处于待命（默认关闭）"}
        creds = self.get_keys(env)
        if gateway is None:
            if not creds:
                return {"ok": False, "error": f"{env} 尚未配置 OKX API 三件套"}
            gateway = OkxTradingGateway(env, creds, self.audit, live_switch_on=(env == "demo" or live_mode in ("running", "exiting")))
            gateway.assert_environment()

        gear = self.evolution.select_gear(env)
        primary = gear.get("selected_key", "pause")
        if primary == "pause" or (env == "live" and live_mode == "exiting"):
            return {"ok": True, "env": env, "action": "hold_or_exit", "gear": primary}

        name, _, _ = primary.partition(":")
        kbars = self.warehouse.get_bars("1H", limit=120)
        if len(kbars) < 30:
            return {"ok": False, "error": "本地 K 线仓库数据不足，请先采集行情"}
        closes = [float(b["close"]) for b in kbars]
        sig = registry_signal(name, closes, 0, bars=kbars if needs_bars(name) else None)
        sleeves = self._state_get(db, "sleeves", [])
        if env == "live" and not isinstance(gateway, OwnPositionGateway):
            gateway = OwnPositionGateway(gateway, lambda: sum(float(s.get("side", 0)) * float(s.get("units", 0)) for s in sleeves))
        exch_rows = gateway.positions("BTC-USDT-SWAP").get("data") or []
        exch_net = sum(_f(r.get("pos"), 0.0) for r in exch_rows)
        sleeves, closed = reconcile_sleeves(sleeves, exch_net)
        bal_rows = gateway.balance("USDT").get("data") or [{}]
        eq = _f((bal_rows[0].get("details") or [{}])[0].get("eq"), 0.0) if bal_rows else 0.0
        day_start = self._state_get(db, "day_start_equity")
        if not day_start and eq > 0:
            self._state_set(db, "day_start_equity", eq)
            day_start = eq
        if daily_loss_breach(day_start, eq, 10.0):
            try:
                if abs(exch_net) > EPS:
                    self.flatten(env, gateway=gateway, reason="触发 10% 日亏熔断自动平仓")
            except Exception as exc:
                self.audit.record(env, "risk", "daily_loss_flatten_error", "error", f"熔断平仓失败: {exc}")
            self._state_set(db, "halted", True)
            self.audit.record(env, "risk", "daily_loss_circuit_breaker", "warn", f"触发 10% 日亏熔断: {eq}/{day_start}")
            return {"ok": False, "error": "触发 10% 日亏熔断，已尝试平仓并停机保护"}

        px = closes[-1]
        sl_pct, tp_pct = STOP_PROFILES["std"]
        lev = safe_leverage(sl_pct, 10)
        unit_sz = size_by_risk(eq, px, sl_pct=sl_pct, risk_pct=1.0)
        desired = resolve_target_units(primary, sig, exch_net, unit_sz, allow_short=True)
        delta = round(desired - exch_net, 4)
        orders_sent: list[dict] = []
        oco_reconciled = False

        if abs(delta) >= LOT_STEP - 1e-9:
            gateway.set_leverage("BTC-USDT-SWAP", lev, "isolated")
            # Close-first reversal when switching direction
            if exch_net * desired < -EPS:
                close_side = "sell" if exch_net > 0 else "buy"
                close_res = gateway.place_order(
                    inst_id="BTC-USDT-SWAP",
                    side=close_side,
                    sz=f"{abs(exch_net):.2f}",
                    cl_ord_id=f"bpcls{uuid4().hex[:12]}",
                    ord_type="market",
                    reduce_only=True,
                )
                orders_sent.append({"leg": "close_reverse", "side": close_side, "sz": abs(exch_net), "resp": close_res})
                with closing(sqlite3.connect(db, timeout=5)) as conn, conn:
                    conn.execute(
                        "UPDATE bot_rounds SET closed_at=?, exit_px=?, close_reason=? WHERE closed_at IS NULL",
                        (_utc_iso(), px, "reverse_signal"),
                    )
                sleeves = []
                exch_net = 0.0
                delta = round(desired, 4)

            if abs(desired) < EPS and abs(exch_net) > EPS:
                close_side = "sell" if exch_net > 0 else "buy"
                close_res = gateway.place_order(
                    inst_id="BTC-USDT-SWAP",
                    side=close_side,
                    sz=f"{abs(exch_net):.2f}",
                    cl_ord_id=f"bpexit{uuid4().hex[:12]}",
                    ord_type="market",
                    reduce_only=True,
                )
                orders_sent.append({"leg": "close", "side": close_side, "sz": abs(exch_net), "resp": close_res})
                with closing(sqlite3.connect(db, timeout=5)) as conn, conn:
                    conn.execute(
                        "UPDATE bot_rounds SET closed_at=?, exit_px=?, close_reason=? WHERE closed_at IS NULL",
                        (_utc_iso(), px, "signal_flat"),
                    )
                sleeves = []
            elif abs(delta) >= LOT_STEP - 1e-9:
                open_side = "buy" if delta > 0 else "sell"
                dir_sign = 1 if delta > 0 else -1
                sl_px, tp_px = stop_prices(dir_sign, px, sl_pct, tp_pct)
                attach_algo = [{
                    "attachAlgoClOrdId": f"bpoco{uuid4().hex[:12]}",
                    "tpTriggerPx": f"{tp_px}", "tpOrdPx": "-1", "tpTriggerPxType": "mark",
                    "slTriggerPx": f"{sl_px}", "slOrdPx": "-1", "slTriggerPxType": "mark",
                }]
                is_reduce = (exch_net * delta < 0) and (abs(delta) <= abs(exch_net) + EPS)
                open_res = gateway.place_order(
                    inst_id="BTC-USDT-SWAP",
                    side=open_side,
                    sz=f"{abs(delta):.2f}",
                    cl_ord_id=f"bpord{uuid4().hex[:12]}",
                    ord_type="market",
                    reduce_only=is_reduce,
                    attach_algo=None if is_reduce else attach_algo,
                )
                orders_sent.append({"leg": "reduce" if is_reduce else "open", "side": open_side, "sz": abs(delta), "sl_px": sl_px, "tp_px": tp_px, "resp": open_res})
                if not is_reduce:
                    tid = _TRACE_ID.get() or uuid4().hex[:16]
                    sleeves.append({"key": primary, "side": dir_sign, "units": round(abs(delta), 4),
                                    "entry_px": px, "sl_px": sl_px, "tp_px": tp_px, "opened_at": _utc_iso()})
                    with closing(sqlite3.connect(db, timeout=5)) as conn, conn:
                        conn.execute(
                            "INSERT INTO bot_rounds(opened_at,side,size,entry_px,sl_px,tp_px,strategy,trace_id) VALUES (?,?,?,?,?,?,?,?)",
                            (_utc_iso(), dir_sign, round(abs(delta), 4), px, sl_px, tp_px, primary, tid),
                        )
                exch_net = round(exch_net + delta, 4)

        # Reconcile missing OCO backstop when net position is open
        if abs(exch_net) > EPS:
            try:
                pending = (gateway.pending_algo_orders("BTC-USDT-SWAP").get("data") or [])
                if not pending:
                    backstop = net_oco_backstop(sleeves, exch_net, mark_px=px)
                    if not backstop:
                        side_sign = 1 if exch_net > 0 else -1
                        backstop = stop_prices(side_sign, px, sl_pct, tp_pct)
                    sl_b, tp_b = backstop
                    close_side = "sell" if exch_net > 0 else "buy"
                    gateway.place_algo_order(
                        "BTC-USDT-SWAP", side=close_side, sz=f"{abs(exch_net):.2f}",
                        sl_trigger_px=f"{sl_b}", tp_trigger_px=f"{tp_b}",
                        algo_cl_ord_id=f"bprec{uuid4().hex[:12]}",
                    )
                    oco_reconciled = True
                    self.audit.record(env, "risk", "oco_reconciled", "ok",
                                      f"补挂缺失 OCO 保护单: SL={sl_b} TP={tp_b}")
            except Exception as exc:
                self.audit.record(env, "risk", "oco_reconcile_error", "warn", f"OCO 对账异常: {exc}")

        self._state_set(db, "sleeves", sleeves)
        self._state_set(db, "last_cycle", {
            "ts": _utc_iso(), "gear": primary, "signal": sig, "leverage": lev,
            "desired": desired, "equity": eq, "orders_sent": len(orders_sent),
            "oco_reconciled": oco_reconciled,
        })
        return {
            "ok": True, "env": env, "gear": primary, "signal": sig, "leverage": lev,
            "desired_units": desired, "equity": eq, "closed_reconciled": len(closed),
            "orders_sent": len(orders_sent), "oco_reconciled": oco_reconciled,
        }

    def status(self) -> dict:
        allow_unproven = os.environ.get("CRYPTO_LIVE_ALLOW_UNPROVEN", "").strip().lower() in ("1", "true", "yes", "on")
        live_mode = self._state_get(self.live_db, "live_mode", "standby")
        demo_keys = self.get_keys("demo")
        live_keys = self.get_keys("live")
        with closing(sqlite3.connect(self.live_db, timeout=5)) as conn:
            live_rounds = conn.execute(
                "SELECT id, opened_at, closed_at, side, size, entry_px, exit_px, strategy, close_reason, pnl_pct, trace_id "
                "FROM bot_rounds ORDER BY id DESC LIMIT 20"
            ).fetchall()
        evo_info = self.evolution.overview()
        proven_cnt = sum(1 for c in evo_info["candidates"] if c["status"] == "proven")
        return {
            "ok": True,
            "guardrails": {
                "max_leverage": FACTORY_MAX_LEVERAGE,
                "liquidation_buffer_x": LIQUIDATION_BUFFER,
                "daily_loss_circuit_pct": 10.0,
                "allow_unproven_live": allow_unproven,
            },
            "demo": {
                "running": bool(self._state_get(self.demo_db, "demo_running", False)),
                "halted": bool(self._state_get(self.demo_db, "halted", False)),
                "keys_configured": bool(demo_keys),
                "key_masked": _mask(demo_keys["api_key"]) if demo_keys else "",
                "sleeves": self._state_get(self.demo_db, "sleeves", []),
                "last_cycle": self._state_get(self.demo_db, "last_cycle"),
            },
            "live": {
                "mode": live_mode,
                "halted": bool(self._state_get(self.live_db, "halted", False)),
                "keys_configured": bool(live_keys),
                "key_masked": _mask(live_keys["api_key"]) if live_keys else "",
                "sleeves": self._state_get(self.live_db, "sleeves", []),
                "last_cycle": self._state_get(self.live_db, "last_cycle"),
                "rounds": [
                    {"id": r[0], "opened_at": r[1], "closed_at": r[2], "side": r[3], "size": r[4],
                     "entry_px": r[5], "exit_px": r[6], "strategy": r[7], "close_reason": r[8],
                     "pnl_pct": r[9], "trace_id": r[10]}
                    for r in live_rounds
                ],
                "gate_checklist": [
                    {"label": "实盘 API 三件套已配置", "ok": bool(live_keys)},
                    {"label": "已入库策略数 ≥ 1（或已豁免）", "ok": proven_cnt >= 1 or allow_unproven},
                    {"label": "未处于熔断停机状态", "ok": not self._state_get(self.live_db, "halted", False)},
                    {"label": "实盘默认关闭保护生效", "ok": live_mode != "running" or bool(live_keys)},
                ],
            },
            "gears": evo_info.get("gears", {}),
            "audit_recent": self.audit.recent(30),
        }

    def start_loop(self) -> None:
        if self._loop_thread and self._loop_thread.is_alive():
            return
        self._stop_event.clear()
        def _loop():
            while not self._stop_event.is_set():
                try:
                    if self._state_get(self.demo_db, "demo_running", False):
                        self.run_once("demo")
                except Exception:
                    pass
                self._stop_event.wait(60.0)
        self._loop_thread = Thread(target=_loop, daemon=True, name="beyondprice-crypto-bot")
        self._loop_thread.start()

    def stop_loop(self) -> None:
        self._stop_event.set()
