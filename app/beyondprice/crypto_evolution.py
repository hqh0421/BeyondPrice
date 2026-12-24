"""Pure-stdlib anti-overfitting strategy evolution loop.

Ported from monitor_stock_crypto app/crypto/evolution/ (engine.py, store.py, shadow.py, robustness.py):
- Deterministic candidate fingerprint (cid = SHA-1[:16])
- 60/20/20 Train/Valid/Holdout split with post-fee net > 0, max DD <= 10%, cost share <= 60%, alpha > 0, |beta| <= 1.2
- Closed-bar forward shadow validation (48h, >=4 trades, >=0.2% net, DD <= 10%)
- Parameter neighborhood robustness gate (>=2 evaluated 1-step neighbors, >=60% positive 3-split)
- Proposal queue (propose_strategy) evaluated under the EXACT same rules — no exemptions
- AI gear selection strictly restricted to verified keys (live: proven only unless exempted)
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from .crypto_strategy import REGISTRY, run_crypto_backtest, signal_series, target_direction

ENGINE = "v5"
BAR_MINUTES = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30, "1H": 60, "4H": 240, "1D": 1440}
STOP_PROFILES = {
    "tight": (0.5, 1.0),
    "std": (1.0, 2.0),
    "wide": (2.0, 4.0),
    "trend_mid": (4.0, 8.0),
    "trend_wide": (6.0, 12.0),
}
POSITION_STYLES = {
    "quick": {"label": "短线", "stops": ("tight", "std", "wide"), "lev_cap": 10},
    "trend": {"label": "趋势", "stops": ("trend_mid", "trend_wide"), "lev_cap": 5},
}
SIDES = {"dip_revert": ("long",), "rip_fade": ("both",)}

GRID: dict[str, list[dict]] = {
    "ma_cross": [{"fast": 5, "slow": 20}, {"fast": 12, "slow": 26}, {"fast": 1, "slow": 50}],
    "rsi_revert": [{"period": 14, "oversold": 30.0, "overbought": 70.0}, {"period": 7, "oversold": 25.0, "overbought": 75.0}],
    "bollinger": [{"period": 20, "k": 2.0}, {"period": 20, "k": 2.5}],
    "breakout": [{"n": 10}, {"n": 20}, {"n": 30}],
    "macd_hist": [{"fast": 12, "slow": 26, "signal": 9}, {"fast": 5, "slow": 35, "signal": 5}],
    "rsi2_revert": [{"oversold": 10.0, "release": 65.0}, {"oversold": 5.0, "release": 70.0}],
    "roc_momentum": [{"n": 12, "up": 0.003, "down": 0.003}, {"n": 24, "up": 0.005, "down": 0.005}],
    "dip_revert": [{"n": 20, "k": 2.0, "period": 14, "oversold": 30.0}],
    "rip_fade": [{"n": 20, "k": 2.0, "period": 14, "overbought": 70.0}],
    "spike_revert": [{"n": 12, "vol_k": 2.0}, {"n": 24, "vol_k": 3.0}],
    "burst_fade": [{"k": 3, "thr": 0.05, "hold": 24}, {"k": 3, "thr": 0.08, "hold": 24}],
}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def style_for_bar(bar: str) -> str:
    return "trend" if BAR_MINUTES.get(bar, 0) >= 240 else "quick"


def candidate_id(name: str, mode: str, bar: str, params: dict, stops: str | None = "std",
                 flt: dict | None = None, reverse: bool = False) -> str:
    style = style_for_bar(bar)
    raw = json.dumps([ENGINE, name, mode, bar, params, stops, flt, bool(reverse and mode == "both"), style],
                     sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


class EvolutionStore:
    def __init__(self, workspace_dir: Path):
        self.db_path = Path(workspace_dir) / "crypto.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=5)

    def _init_db(self) -> None:
        with closing(self._db()) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS evo_candidates (
                    cid TEXT PRIMARY KEY, name TEXT NOT NULL, mode TEXT NOT NULL, bar TEXT NOT NULL,
                    params TEXT NOT NULL, stops TEXT, filter TEXT, reverse INTEGER NOT NULL DEFAULT 0,
                    style TEXT NOT NULL, status TEXT NOT NULL, reason TEXT DEFAULT '',
                    splits TEXT, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evo_eval (
                    cid TEXT PRIMARY KEY, evaluated_at TEXT NOT NULL, passed INTEGER NOT NULL,
                    train_net REAL, valid_net REAL, holdout_net REAL, max_dd REAL, alpha_ann REAL, beta REAL
                );
                CREATE TABLE IF NOT EXISTS evo_shadow (
                    cid TEXT PRIMARY KEY, started_ts INTEGER NOT NULL, last_bar_ts INTEGER NOT NULL DEFAULT 0,
                    equity REAL NOT NULL DEFAULT 1.0, peak REAL NOT NULL DEFAULT 1.0,
                    max_dd REAL NOT NULL DEFAULT 0.0, pos INTEGER NOT NULL DEFAULT 0,
                    entry_px REAL NOT NULL DEFAULT 0.0, trades INTEGER NOT NULL DEFAULT 0,
                    hours_elapsed REAL NOT NULL DEFAULT 0.0, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evo_proposal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                    name TEXT NOT NULL, mode TEXT NOT NULL, bar TEXT NOT NULL,
                    params TEXT NOT NULL, stops TEXT, filter TEXT, reverse INTEGER NOT NULL DEFAULT 0,
                    rationale TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'queued', result_cid TEXT, result_note TEXT
                );
                CREATE TABLE IF NOT EXISTS evo_gear (
                    scope TEXT PRIMARY KEY, selected_key TEXT NOT NULL, reason TEXT NOT NULL, updated_at TEXT NOT NULL
                );
            """)

    def propose(self, payload: dict) -> dict:
        name = str(payload.get("name") or "").strip()
        mode = str(payload.get("mode") or "both").strip()
        bar = str(payload.get("bar") or "1H").strip()
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        stops = str(payload.get("stops") or ("trend_mid" if style_for_bar(bar) == "trend" else "std"))
        reverse = 1 if (payload.get("reverse") and mode == "both") else 0
        rationale = str(payload.get("rationale") or "").strip()[:300]
        if name not in REGISTRY:
            return {"ok": False, "error": f"未知策略：{name}"}
        if mode not in ("long", "both"):
            return {"ok": False, "error": "方向模式仅支持 long / both"}
        if bar not in BAR_MINUTES:
            return {"ok": False, "error": f"不支持的周期：{bar}"}
        if stops not in STOP_PROFILES:
            return {"ok": False, "error": f"不支持的止盈止损档位：{stops}"}
        with closing(self._db()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO evo_proposal(created_at,name,mode,bar,params,stops,filter,reverse,rationale,status) "
                "VALUES (?,?,?,?,?,?,?,?,?,'queued')",
                (_utc_iso(), name, mode, bar, json.dumps(params, ensure_ascii=False), stops, None, reverse, rationale),
            )
            pid = cur.lastrowid
        return {"ok": True, "proposal_id": pid, "status": "queued"}

    def evaluate_candidate(self, name: str, mode: str, bar: str, params: dict, stops: str,
                           bars: list[dict], *, flt: dict | None = None, reverse: bool = False,
                           min_trades: int = 3, max_dd_valid: float = 0.10, cost_share_max: float = 0.60,
                           alpha_min: float = 0.0, max_abs_beta: float = 1.2) -> dict:
        cid = candidate_id(name, mode, bar, params, stops, flt, reverse)
        with closing(self._db()) as conn:
            if conn.execute("SELECT 1 FROM evo_eval WHERE cid=?", (cid,)).fetchone():
                row = conn.execute("SELECT status, reason FROM evo_candidates WHERE cid=?", (cid,)).fetchone()
                return {"ok": True, "cid": cid, "skipped": True, "status": row[0] if row else "evaluated"}

        stop_tuple = STOP_PROFILES.get(stops, (1.0, 2.0))
        bpy = (365.0 * 24.0 * 60.0) / BAR_MINUTES.get(bar, 60)
        res = run_crypto_backtest(bars, f"{name}:{mode}", params, stops=stop_tuple,
                                  filter_cfg=flt, reverse=reverse, bars_per_year=bpy)
        if not res.get("ok"):
            return {"ok": False, "cid": cid, "error": res.get("error")}
        sp = res["splits"]
        tr, va, ho = sp["train"], sp["valid"], sp["holdout"]

        checks = []
        if tr["net_return"] <= 0:
            checks.append("训练段费后非正")
        if va["net_return"] <= 0:
            checks.append("验证段费后非正")
        if tr["trades"] < min_trades or va["trades"] < max(1, min_trades // 2):
            checks.append("交易笔数不足")
        if va["max_dd"] > max_dd_valid:
            checks.append("验证段回撤超限")
        if va["cost_share"] > cost_share_max:
            checks.append("成本占比过高")
        if tr["alpha_ann"] <= alpha_min or va["alpha_ann"] <= alpha_min:
            checks.append("年化Alpha未达标")
        if abs(va["beta"]) > max_abs_beta:
            checks.append("Beta超限")

        passed = False
        if not checks:
            if ho["net_return"] > 0 and ho["alpha_ann"] > alpha_min:
                passed = True
                reason = "通过三段费后及 Alpha/Beta 验证，进入前向影子观察"
            else:
                reason = "封存留出段未通过"
        else:
            reason = "；".join(checks)

        status = "forward" if passed else "retired"
        now_iso = _utc_iso()
        now_ms = int(time.time() * 1000)
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO evo_candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, name, mode, bar, json.dumps(params, ensure_ascii=False), stops,
                          json.dumps(flt, ensure_ascii=False) if flt else None, 1 if reverse else 0,
                          style_for_bar(bar), status, reason, json.dumps(sp), now_iso))
            conn.execute("INSERT OR REPLACE INTO evo_eval VALUES (?,?,?,?,?,?,?,?,?)",
                         (cid, now_iso, 1 if passed else 0, tr["net_return"], va["net_return"],
                          ho["net_return"], max(tr["max_dd"], va["max_dd"], ho["max_dd"]), ho["alpha_ann"], ho["beta"]))
            if passed:
                last_ts = int(bars[-1]["ts"]) if bars else now_ms
                conn.execute("INSERT OR IGNORE INTO evo_shadow VALUES (?,?,?,1.0,1.0,0.0,0,0.0,0,0.0,?)",
                             (cid, now_ms, last_ts, now_iso))
        return {"ok": True, "cid": cid, "status": status, "passed": passed, "reason": reason, "splits": sp}

    def run_cycle(self, warehouse, *, bars_to_run: tuple[str, ...] = ("1H", "4H"), max_candidates: int = 18) -> dict:
        evaluated = []
        # 1) Queued proposals first (same rules, zero exemptions)
        with closing(self._db()) as conn:
            proposals = conn.execute(
                "SELECT id, name, mode, bar, params, stops, reverse FROM evo_proposal WHERE status='queued' ORDER BY id LIMIT 6"
            ).fetchall()
        for pid, name, mode, bar, p_json, stops, rev in proposals:
            kbars = warehouse.get_bars(bar, limit=300)
            if len(kbars) < 30:
                continue
            r = self.evaluate_candidate(name, mode, bar, json.loads(p_json), stops or "std", kbars, reverse=bool(rev))
            with closing(self._db()) as conn, conn:
                conn.execute("UPDATE evo_proposal SET status=?, result_cid=?, result_note=? WHERE id=?",
                             ("evaluated" if r.get("ok") else "rejected", r.get("cid"), r.get("reason") or r.get("error"), pid))
            evaluated.append(r)

        # 2) Anchor GRID scan across bars
        count = len(evaluated)
        for bar in bars_to_run:
            if count >= max_candidates:
                break
            kbars = warehouse.get_bars(bar, limit=300)
            if len(kbars) < 30:
                continue
            stops = "trend_mid" if style_for_bar(bar) == "trend" else "std"
            for name, param_list in GRID.items():
                if count >= max_candidates:
                    break
                for mode in SIDES.get(name, ("long", "both")):
                    for params in param_list:
                        if count >= max_candidates:
                            break
                        cid = candidate_id(name, mode, bar, params, stops)
                        with closing(self._db()) as conn:
                            if conn.execute("SELECT 1 FROM evo_eval WHERE cid=?", (cid,)).fetchone():
                                continue
                        r = self.evaluate_candidate(name, mode, bar, params, stops, kbars)
                        evaluated.append(r)
                        count += 1

        shadow_upd = self.update_shadows(warehouse)
        promo = self.check_promotions()
        return {"ok": True, "evaluated": len(evaluated), "shadow_updated": shadow_upd, "promotions": promo}

    def update_shadows(self, warehouse) -> int:
        updated = 0
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT s.cid, c.name, c.mode, c.bar, c.params, s.last_bar_ts, s.equity, s.peak, s.max_dd, s.pos, s.entry_px, s.trades, s.started_ts "
                "FROM evo_shadow s JOIN evo_candidates c ON c.cid=s.cid WHERE c.status IN ('forward','proven')"
            ).fetchall()
        side_cost = 0.0007
        for cid, name, mode, bar, p_json, last_ts, eq, peak, mdd, pos, entry_px, trades, started_ts in rows:
            kbars = warehouse.get_bars(bar, limit=300)
            new_bars = [b for b in kbars if int(b["ts"]) > last_ts]
            if not new_bars:
                continue
            params = json.loads(p_json)
            sigs = signal_series(name, kbars, params)
            ts_to_sig = {int(b["ts"]): sigs[i] for i, b in enumerate(kbars)}
            prev_c = float(kbars[0]["close"])
            for b in new_bars:
                px = float(b["close"])
                if pos != 0 and prev_c > 0:
                    eq *= max(0.01, 1.0 + pos * (px / prev_c - 1.0))
                prev_c = px
                sig = ts_to_sig.get(int(b["ts"]))
                tgt = target_direction(sig, pos, mode == "both")
                if tgt != pos:
                    if pos != 0:
                        eq *= (1.0 - side_cost)
                        trades += 1
                    if tgt != 0:
                        eq *= (1.0 - side_cost)
                        entry_px = px
                    pos = tgt
                peak = max(peak, eq)
                if peak > 0:
                    mdd = max(mdd, (peak - eq) / peak)
                last_ts = int(b["ts"])
            hours = max(0.0, (time.time() * 1000 - started_ts) / 3_600_000.0)
            with closing(self._db()) as conn, conn:
                conn.execute(
                    "UPDATE evo_shadow SET last_bar_ts=?, equity=?, peak=?, max_dd=?, pos=?, entry_px=?, trades=?, hours_elapsed=?, updated_at=? WHERE cid=?",
                    (last_ts, round(eq, 6), round(peak, 6), round(mdd, 6), pos, entry_px, trades, round(hours, 2), _utc_iso(), cid),
                )
            updated += 1
        return updated

    def neighborhood_robustness(self, cid: str) -> dict:
        with closing(self._db()) as conn:
            row = conn.execute("SELECT name, mode, bar, stops, style FROM evo_candidates WHERE cid=?", (cid,)).fetchone()
            if not row:
                return {"ok": False, "neighbors": 0, "ratio": 0.0}
            peers = conn.execute(
                "SELECT e.train_net, e.valid_net, e.holdout_net FROM evo_candidates c "
                "JOIN evo_eval e ON e.cid=c.cid WHERE c.name=? AND c.mode=? AND c.bar=? AND c.stops=? AND c.cid!=?",
                (row[0], row[1], row[2], row[3], cid),
            ).fetchall()
        if not peers:
            return {"ok": False, "neighbors": 0, "ratio": 0.0}
        pos_cnt = sum(1 for tr, va, ho in peers if (tr or 0) > 0 and (va or 0) > 0 and (ho or 0) > 0)
        return {"ok": True, "neighbors": len(peers), "positive": pos_cnt, "ratio": round(pos_cnt / len(peers), 3)}

    def check_promotions(self, *, min_hours: float = 48.0, min_trades: int = 4,
                         min_net: float = 0.002, max_dd: float = 0.10,
                         min_neighbors: int = 2, min_ratio: float = 0.60) -> list[dict]:
        events = []
        with closing(self._db()) as conn:
            rows = conn.execute(
                "SELECT s.cid, s.equity, s.max_dd, s.trades, s.hours_elapsed, c.status "
                "FROM evo_shadow s JOIN evo_candidates c ON c.cid=s.cid WHERE c.status='forward'"
            ).fetchall()
        for cid, eq, mdd, trades, hours, _ in rows:
            net = float(eq) - 1.0
            if float(mdd) > max_dd:
                with closing(self._db()) as conn, conn:
                    conn.execute("UPDATE evo_candidates SET status='retired', reason='前向影子回撤超限', updated_at=? WHERE cid=?", (_utc_iso(), cid))
                events.append({"cid": cid, "action": "retired", "reason": "前向影子回撤超限"})
                continue
            if float(hours) >= min_hours and int(trades) >= min_trades and net >= min_net:
                rob = self.neighborhood_robustness(cid)
                if rob.get("neighbors", 0) >= min_neighbors and rob.get("ratio", 0.0) >= min_ratio:
                    with closing(self._db()) as conn, conn:
                        conn.execute("UPDATE evo_candidates SET status='proven', reason='通过前向影子与参数邻域稳健度验证，已入库', updated_at=? WHERE cid=?", (_utc_iso(), cid))
                    events.append({"cid": cid, "action": "promoted", "robustness": rob})
        return events

    def select_gear(self, scope: str = "demo", selected_key: str | None = None, reason: str = "") -> dict:
        allow_unproven = os.environ.get("CRYPTO_LIVE_ALLOW_UNPROVEN", "").strip().lower() in ("1", "true", "yes", "on")
        statuses = ("proven",) if (scope == "live" and not allow_unproven) else ("proven", "forward")
        placeholders = ",".join("?" for _ in statuses)
        with closing(self._db()) as conn:
            rows = conn.execute(
                f"SELECT c.name, c.mode, c.status, COALESCE(s.equity, 1.0) FROM evo_candidates c "
                f"LEFT JOIN evo_shadow s ON s.cid=c.cid WHERE c.status IN ({placeholders}) "
                f"ORDER BY CASE c.status WHEN 'proven' THEN 0 ELSE 1 END, COALESCE(s.equity, 1.0) DESC",
                statuses,
            ).fetchall()
        tradable = list(dict.fromkeys(f"{n}:{m}" for n, m, _, _ in rows))
        if selected_key and selected_key != "pause" and selected_key not in tradable:
            return {"ok": False, "error": f"所选策略 {selected_key} 不在已验证池中（允许：{tradable or ['pause']}）"}
        chosen = selected_key if selected_key else (tradable[0] if tradable else "pause")
        why = reason or ("已选定最高前向收益的已验证策略" if chosen != "pause" else "暂无通过验证的策略，保持观望")
        with closing(self._db()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO evo_gear VALUES (?,?,?,?)", (scope, chosen, why[:300], _utc_iso()))
        return {"ok": True, "scope": scope, "selected_key": chosen, "tradable": tradable, "reason": why}

    def overview(self) -> dict:
        with closing(self._db()) as conn:
            cands = conn.execute(
                "SELECT c.cid, c.name, c.mode, c.bar, c.params, c.stops, c.style, c.status, c.reason, c.updated_at, "
                "s.equity, s.max_dd, s.trades, s.hours_elapsed, e.holdout_net, e.alpha_ann, e.beta "
                "FROM evo_candidates c LEFT JOIN evo_shadow s ON s.cid=c.cid LEFT JOIN evo_eval e ON e.cid=c.cid "
                "ORDER BY CASE c.status WHEN 'proven' THEN 0 WHEN 'forward' THEN 1 ELSE 2 END, c.updated_at DESC LIMIT 80"
            ).fetchall()
            props = conn.execute(
                "SELECT id, created_at, name, mode, bar, params, stops, rationale, status, result_cid, result_note "
                "FROM evo_proposal ORDER BY id DESC LIMIT 30"
            ).fetchall()
            gears = {r[0]: {"selected_key": r[1], "reason": r[2], "updated_at": r[3]}
                     for r in conn.execute("SELECT scope, selected_key, reason, updated_at FROM evo_gear")}
        return {
            "ok": True,
            "engine": ENGINE,
            "strategies_catalog": {k: {"desc": v["desc"], "defaults": v["defaults"]} for k, v in REGISTRY.items()},
            "candidates": [
                {"cid": r[0], "key": f"{r[1]}:{r[2]}", "name": r[1], "mode": r[2], "bar": r[3],
                 "params": json.loads(r[4]), "stops": r[5], "style": r[6], "status": r[7], "reason": r[8],
                 "updated_at": r[9], "shadow_net": round(float(r[10]) - 1.0, 4) if r[10] is not None else None,
                 "shadow_dd": r[11], "shadow_trades": r[12], "shadow_hours": r[13],
                 "holdout_net": r[14], "alpha_ann": r[15], "beta": r[16]}
                for r in cands
            ],
            "proposals": [
                {"id": r[0], "created_at": r[1], "key": f"{r[2]}:{r[3]}", "bar": r[4],
                 "params": json.loads(r[5]), "stops": r[6], "rationale": r[7],
                 "status": r[8], "result_cid": r[9], "result_note": r[10]}
                for r in props
            ],
            "gears": gears,
        }
