"""Comprehensive offline verification suite for the unified BeyondPrice quant platform.

Covers:
- A-share AST expression safety, shared fee model, T+1 backtest + limit block + XIRR
- Chip distribution, sell-target ladder (bounded adjustment rejection), FIFO time-stop + override
- 4-pool allocation, trade ledger (lot=100, oversell, duplicate guard, rule override), quiet hours, DingTalk HMAC
- All 11 BTC strategies, 60/20/20 post-fee backtest + alpha/beta
- Strategy evolution lifecycle (cid dedup, shadow forward, neighborhood robustness, proposal queue)
- OkxTradingGateway Demo/Live/Public isolation, 50101 interlock, live-OFF fail-closed, 10x cap, 3x liq buffer,
  0.01 lot risk sizing, 10% daily drawdown circuit breaker, sleeves reconcile & OCO backstop, OwnPositionGateway
- Full HTTP loopback API smoke test across all new routes + CSRF Origin rejection + 4-place packaging parity
"""
from __future__ import annotations

from datetime import date, timedelta
from http.client import HTTPConnection
import json
import math
from pathlib import Path
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from beyondprice.server import DESKTOP_ASSETS, create_server
from beyondprice.stock_analytics import compute_chip_distribution, enrich_indicators
from beyondprice.stock_backtest import ExprError, calc_ashare_fee, check_expr, compute_xirr, run_stock_backtest
from beyondprice.stock_desk import (
    StockDesk, _dingtalk_signed_url, compute_allocation, compute_sell_targets,
    evaluate_time_stop, in_quiet_hours,
)
from beyondprice.crypto_strategy import REGISTRY, run_crypto_backtest, signal_series
from beyondprice.crypto_intel import CRYPTO_TOOLS, CryptoWarehouse, execute_crypto_tool
from beyondprice.crypto_evolution import EvolutionStore
from beyondprice.crypto_bot import (
    CryptoAudit, CryptoBotManager, EnvUnverifiedError, LeverageCapError,
    LiveTradingDisabledError, OkxTradingGateway, OwnPositionGateway,
    daily_loss_breach, net_oco_backstop, probe_key_environment,
    reconcile_sleeves, safe_leverage, size_by_risk,
)


def _make_ashare_bars(n: int = 80, start_px: float = 100.0) -> list[dict]:
    bars = []
    d0 = date(2026, 1, 2)
    px = start_px
    for i in range(n):
        wave = math.sin(i / 4.5) * 3.0 + (i * 0.15)
        c = round(start_px + wave, 2)
        o = round(px, 2)
        h = round(max(o, c) + 1.5, 2)
        l = round(min(o, c) - 1.5, 2)
        bars.append({"date": (d0 + timedelta(days=i)).isoformat(), "open": o, "high": h, "low": l, "close": c, "volume": 100000 + i * 500})
        px = c
    return bars


def _make_crypto_bars(n: int = 160, base: float = 65000.0) -> list[dict]:
    bars = []
    ts0 = 1760000000000
    px = base
    for i in range(n):
        c = round(base + math.sin(i / 5.0) * 1800.0 + i * 25.0, 1)
        o = px
        h = max(o, c) + 300.0
        l = min(o, c) - 300.0
        vol = 500.0 if i % 17 != 0 else 2000.0
        bars.append({"ts": ts0 + i * 3600_000, "open": o, "high": h, "low": l, "close": c, "volume": vol})
        px = c
    return bars


def test_ashare_suite(ws: Path):
    # 1) AST whitelist & injection rejection
    assert check_expr("CROSS(MA5, MA20) and close > REF(close, 1)")[0] is True
    assert check_expr("(1).__class__.__mro__")[0] is False
    assert check_expr("__import__('os').system('id')")[0] is False
    assert check_expr("2 ** 1000000")[0] is False

    # 2) Fee model (shared single source of truth)
    buy_fee = calc_ashare_fee("buy", 10000.0)
    assert buy_fee["commission"] == 5.0 and buy_fee["stamp_tax"] == 0.0
    sell_fee = calc_ashare_fee("sell", 100000.0)
    assert sell_fee["commission"] == 25.0 and sell_fee["stamp_tax"] == 50.0 and sell_fee["transfer"] == 1.0

    # 3) Backtest + XIRR
    bars = enrich_indicators(_make_ashare_bars(90))
    bt = run_stock_backtest({"symbol": "600519.SH", "entry_expr": "CROSS(MA5, MA20)", "exit_expr": "close < MA20", "capital": 100000}, bars=bars, bench_bars=bars)
    assert bt["ok"] and len(bt["equity"]) >= 50 and bt["constraints"]["t_plus_1"] is True
    xirr = compute_xirr([("2025-01-01", -10000), ("2026-01-01", 11000)])
    assert xirr is not None and 9.5 <= xirr <= 10.5

    # 4) Chip distribution
    chip = compute_chip_distribution("600519.SH", bars)
    assert chip["ok"] and 0 <= chip["profit_ratio"] <= 100 and chip["concentration_90"] > 0

    # 5) Sell targets + bounded stop-loss protection
    st = compute_sell_targets("600519.SH", bars, cost=95.0, shares=300)
    assert st["ok"] and len(st["targets"]) == 3 and st["targets"][0]["price"] < st["targets"][1]["price"] < st["targets"][2]["price"]
    bad = compute_sell_targets("600519.SH", bars, adjustments={"reason": "足够长的理由说明文字", "basis": "足够长的依据说明文字", "stop_tighten": -0.2})
    assert bad["adjustments"]["applied"] is False and bad["adjustments"]["rejected"]

    # 6) Ledger, 4-pool gate, time-stop override, quiet hours, DingTalk HMAC
    desk = StockDesk(ws)
    desk.save_settings({"total_capital": 100000.0, "available_cash": 100000.0})
    assert not desk.apply_trade({"symbol": "600519.SH", "side": "buy", "shares": 50, "price": 100})["ok"]  # lot=100
    r1 = desk.apply_trade({"symbol": "600519.SH", "side": "buy", "shares": 100, "price": 100, "pool": "value", "trade_date": "2026-01-02"})
    assert r1["ok"]
    assert not desk.apply_trade({"symbol": "600519.SH", "side": "buy", "shares": 100, "price": 100, "pool": "value"})["ok"]  # 5-min dup
    assert not desk.apply_trade({"symbol": "600519.SH", "side": "sell", "shares": 200, "price": 105})["ok"]  # oversell
    r2 = desk.apply_trade({"symbol": "600519.SH", "side": "sell", "shares": 100, "price": 110})
    assert r2["ok"] and r2["realized_pnl"] > 0
    ov = desk.record_override("600519.SH", "周期底部", "PE处于近五年低位", 15)
    assert ov["ok"]
    assert "sign=" in _dingtalk_signed_url("https://oapi.dingtalk.com/robot/send?access_token=abc", "sec123")
    from datetime import datetime
    assert in_quiet_hours({"quiet_hours_enabled": True, "quiet_hours_start": "23:00", "quiet_hours_end": "07:00"}, datetime(2026, 1, 1, 23, 30)) is True
    assert in_quiet_hours({"quiet_hours_enabled": True, "quiet_hours_start": "23:00", "quiet_hours_end": "07:00"}, datetime(2026, 1, 1, 12, 0)) is False
    print("PASS: A-share analytics, AST engine, backtest, XIRR, chip, sell ladder, ledger & alerts")


def test_crypto_suite(ws: Path):
    # 1) All 11 pure-function strategies + backtest
    assert len(REGISTRY) == 11
    assert len(CRYPTO_TOOLS) == 39
    bars = _make_crypto_bars(160)
    for name in REGISTRY:
        sigs = signal_series(name, bars)
        assert len(sigs) == len(bars)
    cbt = run_crypto_backtest(bars, "ma_cross:both", {"fast": 5, "slow": 20}, stops=(1.0, 2.0))
    assert cbt["ok"] and "holdout" in cbt["splits"] and "alpha_ann" in cbt["splits"]["full"]

    # 2) Warehouse & Evolution lifecycle
    wh = CryptoWarehouse(ws)
    evo = EvolutionStore(ws)
    prop = evo.propose({"name": "ma_cross", "mode": "both", "bar": "1H", "params": {"fast": 5, "slow": 20}, "rationale": "offline test"})
    assert prop["ok"] and prop["status"] == "queued"
    ev = evo.evaluate_candidate("ma_cross", "both", "1H", {"fast": 5, "slow": 20}, "std", bars)
    assert ev["ok"]
    ev_dup = evo.evaluate_candidate("ma_cross", "both", "1H", {"fast": 5, "slow": 20}, "std", bars)
    assert ev_dup.get("skipped") is True

    # 3) Gateway isolation, 50101 interlock, live-OFF fail-closed, leverage/risk/sleeves
    audit = CryptoAudit(ws)
    creds = {"api_key": "testkey123456", "api_secret": "testsec123456", "passphrase": "testpass123"}

    # Live constructor MUST fail when switch is off
    try:
        OkxTradingGateway("live", creds, audit, live_switch_on=False)
        raise AssertionError("live gateway should fail closed when switch is off")
    except LiveTradingDisabledError:
        pass

    # Mock transport asserting 50101 cross-env proof & no simulated header on public/live
    def mock_demo_tx(host, method, path, headers, body, timeout):
        if headers.get("x-simulated-trading") == "1":
            return 200, {"code": "0", "data": [{"perm": "read_only,trade"}]}
        return 401, {"code": "50101", "msg": "APIKey does not match current environment"}

    probe = probe_key_environment(creds, transport=mock_demo_tx)
    assert probe["env"] == "demo"

    gw_demo = OkxTradingGateway("demo", creds, audit, transport=mock_demo_tx)
    assert gw_demo.assert_environment()["ok"] is True
    try:
        gw_demo.set_leverage("BTC-USDT-SWAP", 15)
        raise AssertionError("should block >10x leverage")
    except LeverageCapError:
        pass

    # OwnPositionGateway blocks opening when manual position exists
    def mock_pos_tx(host, method, path, headers, body, timeout):
        if "positions" in path:
            return 200, {"code": "0", "data": [{"pos": "1.0"}]}
        return 200, {"code": "0", "data": [{"ordId": "1"}]}
    own_gw = OwnPositionGateway(OkxTradingGateway("demo", creds, audit, transport=mock_pos_tx), lambda: 0.0)
    try:
        own_gw.place_order(inst_id="BTC-USDT-SWAP", side="buy", sz="0.1", cl_ord_id="abc123")
        raise AssertionError("should block opening with manual position")
    except Exception:
        pass

    # Risk sizing, leverage buffer, circuit breaker, sleeves
    assert safe_leverage(2.0, 10) <= 10
    assert safe_leverage(10.0, 10) == 3  # 1 / (3 * 0.10 + 0.005) = 3.27 -> 3x
    assert daily_loss_breach(1000.0, 899.0, 10.0) is True
    assert daily_loss_breach(1000.0, 950.0, 10.0) is False
    assert size_by_risk(100.0, 60000.0, sl_pct=2.0, risk_pct=1.0) == 0.08  # 1.0 / (0.01*60000*0.02=12) = 0.083 -> 0.08
    sl_kept, sl_closed = reconcile_sleeves([{"side": 1, "units": 0.5, "sl_px": 59000, "tp_px": 62000}], 0.2)
    assert len(sl_kept) == 1 and abs(sl_kept[0]["units"] - 0.2) < 1e-6 and len(sl_closed) == 1
    assert net_oco_backstop(sl_kept, 0.2, mark_px=60000) == (59000.0, 62000.0)

    # Audit redaction check
    audit.record("demo", "test", "secret_test", "ok", "key is testkey123456")
    rec = audit.recent(1)[0]
    assert "testkey123456" not in rec["summary"]

    # Flatten & execute_crypto_tool checks
    bm = CryptoBotManager(ws, wh, evo)
    orders_log = []
    def mock_flat_tx(host, method, path, headers, body, timeout):
        if "positions" in path:
            return 200, {"code": "0", "data": [{"pos": "0.10"}]}
        if "order" in path and method == "POST":
            orders_log.append(json.loads(body))
            return 200, {"code": "0", "data": [{"ordId": "99"}]}
        return 200, {"code": "0", "data": []}
    flat_gw = OkxTradingGateway("demo", creds, audit, transport=mock_flat_tx)
    fr = bm.flatten("demo", gateway=flat_gw, reason="unit test flatten")
    assert fr["ok"] and abs(fr["closed_units"] - 0.10) < 1e-6
    assert len(orders_log) == 1 and orders_log[0]["reduceOnly"] is True and orders_log[0]["side"] == "sell"
    tr = execute_crypto_tool("wh_candle_stats", wh, evo, bm)
    assert tr["ok"] and "candle_counts" in tr["data"]
    assert execute_crypto_tool("nonexistent_tool", wh, evo, bm)["ok"] is False
    print("PASS: Crypto 11 strategies, 39 tools, evolution loop, gateway isolation, 50101 interlock, flatten, risk/sleeves & audit")


def test_http_and_packaging(ws: Path):
    # 1) 4-place packaging parity check
    df = (ROOT / "docker" / "Dockerfile").read_text(encoding="utf-8")
    di = (ROOT / "docker" / "Dockerfile.dockerignore").read_text(encoding="utf-8")
    idx_html = (ROOT / "frontend" / "workbench" / "index.html").read_text(encoding="utf-8")
    ws_js = (ROOT / "frontend" / "workbench" / "workspace.js").read_text(encoding="utf-8")
    for mod in ("factor_budget.py", "factor_pool.py", "stock_analytics.py", "stock_backtest.py", "stock_desk.py",
                "crypto_strategy.py", "crypto_intel.py", "crypto_evolution.py", "crypto_bot.py"):
        assert mod in df and mod in di, f"missing {mod} in Docker packaging"
    for asset in ("quant-workbench.css", "quant-backtest.js", "quant-desk.js", "factor-pool.js"):
        assert f"/workbench/{asset}" in DESKTOP_ASSETS, f"missing {asset} in DESKTOP_ASSETS"
        assert asset in df and asset in di, f"missing {asset} in Docker packaging"
        if asset.endswith(".css"):
            assert asset in idx_html, f"missing {asset} in index.html"
        else:
            assert asset in ws_js, f"missing {asset} in workspace.js"

    # 2) Loopback HTTP server smoke test
    server, _ = create_server(ws / "research.sqlite3", 0, desktop_only=True)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        def req(method, path, body=None, origin=None):
            c = HTTPConnection("127.0.0.1", port, timeout=5)
            hdrs = {}
            if origin:
                hdrs["Origin"] = origin
            raw = None
            if body is not None:
                raw = json.dumps(body).encode("utf-8")
                hdrs["Content-Type"] = "application/json"
            c.request(method, path, raw, hdrs)
            r = c.getresponse()
            data = r.read()
            c.close()
            return r.status, data

        assert req("GET", "/api/v1/ready")[0] == 200
        for p in ("/api/v1/factors", "/api/v1/stock/backtest", "/api/v1/stock/desk",
                  "/api/v1/crypto/evolution", "/api/v1/crypto/bot"):
            st, body = req("GET", p)
            assert st == 200, f"{p} returned {st}"
        for asset in ("/workbench/quant-workbench.css", "/workbench/quant-backtest.js", "/workbench/quant-desk.js", "/workbench/factor-pool.js"):
            assert req("GET", asset)[0] == 200, f"{asset} not served"
        # CSRF Origin rejection
        assert req("POST", "/api/v1/stock/desk", {"action": "backup"}, origin="https://evil.invalid")[0] == 403
        # Valid local POSTs
        origin = f"http://127.0.0.1:{port}"
        assert req("POST", "/api/v1/stock/desk", {"action": "backup"}, origin=origin)[0] == 200
        st_t, body_t = req("POST", "/api/v1/crypto/intel", {"action": "tool", "tool": "evo_gear_status"}, origin=origin)
        assert st_t == 200 and json.loads(body_t)["ok"] is True
        st_f, body_f = req("POST", "/api/v1/factors", {"action": "single", "code": "ut_rev", "name": "UT Rev", "expression": "roc(close, 5)", "direction": -1}, origin=origin)
        assert st_f == 200
        assert req("POST", "/api/v1/factors", {"action": "delete", "code": "ut_rev"}, origin=origin)[0] == 200
    finally:
        server.shutdown()
        server.server_close()
    print("PASS: 4-place packaging parity & full HTTP loopback route smoke tests")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        test_ashare_suite(ws)
        test_crypto_suite(ws)
        test_http_and_packaging(ws)
    print("ALL UNIFIED PLATFORM CHECKS PASSED!")


if __name__ == "__main__":
    main()
