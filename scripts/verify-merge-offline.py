"""Synthetic, offline integration tests for the public research and factor workbench."""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.ai_public_tools import _plan, collect_public_tools
from beyondprice.ai_research import AiResearch, ResearchProblem, _collect_report_evidence, _facts, _report_review
from beyondprice.data.ashare_public import ASharePublicFallback, PublicAShareError
from beyondprice.data.ashare_research import ASharePublicResearch, PublicResearchError
from beyondprice.data.ttl_cache import TTLCache, ttl_for
from beyondprice.data.valuation_engine import compute_valuation_scenarios, compute_financial_quality
from beyondprice.factor_pool import FactorPool, FactorError, build_series_map, validate_series
from beyondprice.live import LiveSources, LiveError, HiThinkError
from beyondprice.server import create_server

SYMBOL = "600000.SH"
CODES = ["mom_rev_5_20", "low_vol_quality"]
NOW = datetime(2026, 12, 24, 2, tzinfo=timezone.utc)
QUOTE = dict(synthetic=False, market="CN_A", instrument_id=SYMBOL, currency="CNY",
             kind="quote", source="Tencent Quote", last_price="10.2", quote_state="reported",
             fallback_source="provider_failover", fallback_reason="HITHINK_NOT_CONFIGURED",
             received_at=NOW.isoformat())


def bars(symbol):
    items = []
    for n in range(160):
        price = 100 + n % 11 + n / 7
        items.append(dict(trading_date=(date(2025, 1, 1) + timedelta(days=n)).isoformat(),
                          close=str(price), open=str(price), high=str(price + 2),
                          low=str(price - 1), volume=str(1200 + n)))
    return dict(synthetic=False, market="CN_A", instrument_id=symbol, kind="daily",
                source="Tencent Quote", venue="XSHG" if symbol.endswith(".SH") else "XSHE", interval="1d", adjust="none", currency="CNY", items=items)


def annual_sample(action, symbol=SYMBOL):
    """Synthetic contract fixture. No real issuer observations."""
    base = dict(synthetic=False, market="CN_A", instrument_id=symbol, currency="CNY",
                source="HiThink Financial-API", received_at=NOW.isoformat())
    if action == "a_quote":
        return dict(base, kind="quote", last_price="10", quote_state="reported")
    if action == "a_daily":
        return {**bars(symbol), **base}
    keys, numbers = {
        "a_income": (("operating_income", "operating_profit", "parent_holder_net_profit"),
                     [(100, 10, -2), (120, 18, 9), (150, 24, 12)]),
        "a_balance": (("accounts_receivable", "assets_total", "total_debt", "holder_equity_total"),
                      [(5, 50, 20, 30), (6, 60, 25, 35), (14, 80, 30, 50)]),
        "a_cash": (("act_cash_flow_net", "pay_fixed_assets_etc_cash"), [(3, 2), (8, 4), (7, 8)]),
    }[action]
    items = [dict(period_end=f"{year}-12-31", disclosed_date=f"{year+1}-03-01",
                  **{k: str(v * 100000000) for k, v in zip(keys, values)})
             for year, values in enumerate(numbers, 2022)]
    return dict(base, kind=action[2:], period="annual", scope="consolidated", items=items)


class Offline(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                                  if not k.startswith("BP_")}, clear=True))
        self.enterContext(patch("http.client.HTTPSConnection.connect",
                                side_effect=AssertionError("unexpected external call")))

    def enabled(self):
        with patch.dict(os.environ, BP_ENABLE_PUBLIC_ASHARE_STANDBY="1"):
            return LiveSources(self.root)

    def test_default_denies_public_sources_and_factor_network(self):
        live = LiveSources(self.root)
        self.assertFalse(any(live.status().values()))
        for action in ("a_daily", "a_income", "a_valuation"):
            with self.assertRaises(LiveError):
                live.query(action, SYMBOL)
        with self.assertRaises(LiveError):
            live.configure({"action": "set_public_ashare", "enabled": True})
        with self.assertRaises(FactorError):
            FactorPool(self.root).validate_factor(CODES[0], SYMBOL)

    def test_late_public_read_cannot_repopulate_new_cache(self):
        live = self.enabled()
        old = live._public_ashare
        entered, release = Event(), Event()
        results = []

        def load(*args):
            entered.set()
            release.wait(3)
            return bars(SYMBOL)

        def worker():
            try:
                results.append(live.factor_history(SYMBOL))
            except LiveError as exc:
                results.append(exc.code)

        with patch.object(old, "_try_order", load):
            th = Thread(target=worker)
            th.start()
            self.assertTrue(entered.wait(2))
            live.configure({"action": "set_public_ashare", "enabled": False})
            with self.assertRaises(LiveError):
                live.factor_history(SYMBOL)
            live.configure({"action": "reset_public_ashare"})
            release.set()
            th.join(4)
        self.assertEqual(results, ["LIVE_SETTINGS_CHANGED"])
        self.assertEqual(live._public_cache.stats()["size"], 0)
        self.assertIsNot(old, live._public_ashare)

    def test_licensed_refusal_does_not_rotate_to_public(self):
        live = self.enabled()
        live.hithink = Mock()
        live.hithink.quote.side_effect = HiThinkError("HITHINK_NOT_AUTHORIZED")
        with patch.object(live._public_ashare, "quote") as alternate:
            with self.assertRaises(HiThinkError):
                live.query("a_quote", SYMBOL)
            alternate.assert_not_called()

    def test_public_standby_projection_requires_provenance(self):
        live = self.enabled()
        with patch.object(live._public_ashare, "quote", return_value=QUOTE):
            self.assertEqual(_facts(live, SYMBOL)[0]["source"], "Tencent Quote")
        for bad in ({"fallback_source": None}, {"stale": True}, {"source": "untrusted"}):
            with self.assertRaises(ResearchProblem):
                _facts(Mock(query=Mock(return_value={**QUOTE, **bad})), SYMBOL)

    def test_enabled_public_report_scenarios_stay_inside_five_tools(self):
        live = self.enabled()
        values = [""] * 54
        for i, value in ((2, "600000"), (3, "10"), (39, "20"), (46, "2"), (52, "1234")):
            values[i] = value
        fixture = ('v_sh600000="' + "~".join(values) + '";').encode()
        provider = ASharePublicResearch(transport=lambda *_: fixture, clock=lambda: NOW)
        live._public_research = provider
        with patch.object(live._public_ashare, "daily", return_value=bars(SYMBOL)), \
                patch.object(provider, "statement", side_effect=PublicResearchError("PUBLIC_ASHARE_UNAVAILABLE")), \
                patch.object(live, "query", wraps=live.query) as read:
            facts, trace, pack = _collect_report_evidence(live, SYMBOL)
        self.assertEqual(read.call_count, 5)
        self.assertEqual(facts[0]["kind"], "valuation_snapshot")
        self.assertEqual(pack["valuation_scenarios"]["pe_used"], "20.00")
        self.assertIsNone(pack["cross_check"])
        self.assertIn("quant_valuation_scenarios", [f["kind"] for f in facts])

    def test_full_pack_includes_every_calculation_and_honors_bar_count(self):
        def read(action, symbol):
            if action == "a_valuation":
                return {**QUOTE, "kind": "valuation", "pe_dynamic": "20", "pb": "1.5"}
            rec = annual_sample(action, symbol)
            if action == "a_daily":
                rec["items"] = rec["items"][:20]
            return rec
        live = Mock()
        live.status.return_value = {"hithink_market": False, "public_ashare_standby": True}
        live.query.side_effect = read
        facts, _, pack = _collect_report_evidence(live, SYMBOL)
        self.assertEqual(len(facts), 20)
        self.assertEqual(facts[-1]["kind"], "quant_falsification")
        self.assertIn("动态 PE", pack["valuation_scenarios"]["methods"][0]["basis_note"])
        self.assertIsNone(pack["technical_risk"]["volume_ratio_vs_20d"])
        self.assertEqual(live.query.call_count, 5)

    def test_full_annual_bridge_reconciles_and_keeps_source_ids(self):
        live = Mock()
        live.status.return_value = {"hithink_market": False}
        live.query.side_effect = annual_sample
        facts, _, pack = _collect_report_evidence(live, SYMBOL)
        self.assertEqual(live.query.call_count, 5)
        self.assertLessEqual(len(facts), 20)
        first, second, third = pack["annual_bridge"]
        self.assertNotIn("profit_yoy_pct", second)
        self.assertEqual(second["revenue_yoy_pct"], "20.00")
        self.assertEqual(second["op_change"], "800000000.00")
        self.assertEqual(second["scale_effect"], "200000000.00")
        self.assertEqual(second["margin_effect"], "600000000.00")
        self.assertEqual(third["cash_after_capex"], "-100000000.00")
        self.assertEqual(third["margin_change_pp"], "1.00")
        self.assertEqual(third["prior_income"], second["inputs"][0])
        for entry in pack["annual_bridge"]:
            self.assertEqual([e["as_of"] for e in facts if e["id"] in entry["inputs"]], [entry["period"]] * 3)
        self.assertEqual(json.loads(next(e["value"] for e in facts if e["kind"] == "quant_annual_bridge")),
                         pack["annual_bridge"])
        self.assertTrue(_report_review("事实 [E1]", pack)["aligned"])

    def test_bridge_no_future_missing_disclosure_or_ambiguous_period_comparison(self):
        for change in ("duplicate", "future", "missing", "zero", "gap", "unknown"):
            def read(action, symbol):
                rec = annual_sample(action, symbol)
                if action == "a_income":
                    middle = rec["items"][1]
                    if change == "duplicate":
                        rec["items"].append(dict(middle, operating_income="3"))
                    elif change == "gap":
                        rec["items"].pop(1)
                    elif change == "zero":
                        middle["operating_income"] = "0"
                    elif change == "unknown":
                        middle["value_basis"] = "provider_unconfirmed"
                    else:
                        middle["disclosed_date"] = "2099-03-01" if change == "future" else None
                return rec
            live = Mock()
            live.status.return_value = {"hithink_market": False}
            live.query.side_effect = read
            facts, _, pack = _collect_report_evidence(live, SYMBOL)
            self.assertNotIn("scale_effect", pack["annual_bridge"][-1], change)
            self.assertNotIn("2099-03", json.dumps(facts))

    def test_no_cash_conversion_for_mixed_sources_or_imputed_capex(self):
        def read(action, symbol):
            rec = annual_sample(action, symbol)
            if action == "a_cash":
                rec.update(source="Eastmoney", fallback_source="provider_failover")
                for item in rec["items"]:
                    item.pop("pay_fixed_assets_etc_cash")
            return rec
        live = Mock()
        live.status.return_value = {"hithink_market": False}
        live.query.side_effect = read
        _, _, pack = _collect_report_evidence(live, SYMBOL)
        self.assertIn("ocf", pack["annual_bridge"][-1])
        self.assertNotIn("cash_after_capex", pack["annual_bridge"][-1])
        self.assertIsNone(pack["financial_quality"]["ocf_to_net_profit"])
        self.assertNotIn("财务三表", pack["coverage_dims"])

    def test_report_review_flags_uncited_numeric_lines_and_missing_headings(self):
        review = _report_review("# 结论与核心分歧\n收入 20 [E1]\n利润率 5%\n1. 待验证", None)
        self.assertEqual(review["uncited_numeric_lines"], [3])
        self.assertEqual(len(review["missing_sections"]), 7)
        self.assertFalse(review["bridge"])

    def test_invalid_symbol_or_stale_record_never_enters_factor_validation(self):
        for changed in ({"stale": True}, {"synthetic": True}, {"source": "unknown"}, {"adjust": "qfq"}):
            pool = FactorPool(self.root, history_reader=lambda s: {**bars(s), **changed})
            with self.assertRaises(FactorError):
                pool.validate_factor(CODES[0], SYMBOL)
        self.assertIsNone(pool._get_factor(CODES[0])["last_validation"])

    def test_public_tool_cannot_cache_wrong_instrument(self):
        data = {"data": {"code": "000001", "klines": ["2026-12-23,1,2,3,4,5"]}}
        cache = TTLCache()
        provider = ASharePublicResearch(transport=lambda *_: json.dumps(data).encode(), cache=cache)
        with self.assertRaises(PublicResearchError):
            provider.query("a_money_flow", SYMBOL)
        self.assertEqual(cache.stats()["size"], 0)

    def test_report_capacity_stops_reads_before_dispatch(self):
        live, models = Mock(), Mock()
        app = AiResearch(self.root, live, models)
        with closing(app._db()) as db, db:
            db.executemany("INSERT INTO ai_reports VALUES (?,?,?)",
                           ((uuid4().hex, SYMBOL, "{}") for _ in range(2000)))
        with self.assertRaises(ResearchProblem) as error:
            app.run(dict(symbol=SYMBOL, question="估值", profile_id="legacy", mode="report", turn_id=uuid4().hex))
        self.assertEqual(error.exception.code, "AI_RESEARCH_STORAGE_FULL")
        live.query.assert_not_called()
        models.generate_research.assert_not_called()

    def test_public_history_scale_window_and_exclusion(self):
        raw = {"data": {"sh600000": {"day": [[d, "10", "11", "12", "9", "7"]
                                             for d in ("2026-12-23", "2026-12-24")]}}}
        wire = Mock(return_value=json.dumps(raw).encode())
        provider = ASharePublicFallback(transport=wire, clock=lambda: NOW, cache=TTLCache())
        rows = provider.daily(SYMBOL, window_days=240)["items"]
        self.assertEqual([(r["trading_date"], r["volume"]) for r in rows], [("2026-12-23", "700")])
        self.assertIn("240", wire.call_args.args[1])
        rows.clear()
        self.assertTrue(provider.daily(SYMBOL, window_days=240)["items"])
        provider.daily(SYMBOL)
        self.assertEqual(wire.call_count, 2)

    def test_secondary_history_failover_preserves_shares(self):
        wire = Mock(side_effect=[PublicAShareError("PUBLIC_ASHARE_UNAVAILABLE"),
                                 b'[{"day":"2026-12-23","open":"10","close":"11","high":"12","low":"9","volume":"7"}]'])
        result = ASharePublicFallback(transport=wire, clock=lambda: NOW).daily(SYMBOL)
        self.assertEqual((result["source"], result["items"][0]["volume"]), ("Sina Finance", "7"))

    def test_public_company_data_uses_authorized_source(self):
        live = self.enabled()
        payload = {"success": True, "result": {"data": [
            {"SECURITY_CODE": "600000", "REPORT_DATE": "2025-12-31", "TOTAL_OPERATE_INCOME": "42"}]}}
        live._public_research = ASharePublicResearch(transport=lambda *_: json.dumps(payload).encode())
        item = live.query("a_income", SYMBOL)
        self.assertEqual(item["items"][0]["operating_income"], "42")
        self.assertEqual(item["fallback_reason"], "HITHINK_NOT_CONFIGURED")
        self.assertEqual(item["source"], "Eastmoney")
        live.configure({"action": "set_public_ashare", "enabled": False})
        with self.assertRaises(LiveError):
            live.query("a_income", SYMBOL)

    def test_ttl_copy_expiry_lru_and_session(self):
        clock = [0]
        cache = TTLCache(max_items=16, mono=lambda: clock[0])
        data = {"nested": [[1]]}
        cache.set(("x",), data, 5)
        data["nested"].clear()
        cache.get(("x",))["nested"][0].clear()
        self.assertEqual(cache.get(("x",)), {"nested": [[1]]})
        clock[0] = 5
        self.assertIsNone(cache.get(("x",)))
        for i in range(17):
            cache.set((i,), 1, 5)
        self.assertEqual(cache.stats()["size"], 16)
        self.assertIsNone(cache.get((0,)))
        self.assertEqual(ttl_for("quote", NOW), 15)
        self.assertEqual(ttl_for("quote", NOW + timedelta(days=2)), 600)

    def test_factor_templates_fixed_weights_and_persistence(self):
        pool = FactorPool(self.root, history_reader=bars)
        result = pool.mine_templates(symbol=SYMBOL)
        self.assertEqual(result["mode"], "fallback_templates")
        self.assertEqual(sum(x["accepted"] for x in result["mined"]), 3)
        self.assertFalse(any(x["accepted"] for x in pool.mine_templates(symbol=SYMBOL)["mined"]))
        result = pool.create_composite({"code": "pair", "components": CODES, "symbol": SYMBOL})
        self.assertTrue(result["validation"]["ok"])
        self.assertEqual(FactorPool(self.root)._get_factor("pair")["last_validation"]["source"], "Tencent Quote")
        matrix = pool.correlation_matrix(CODES, SYMBOL)["matrix"]
        self.assertEqual(matrix[0][1], matrix[1][0])
        self.assertIsNotNone(matrix[0][1])

    def test_composite_future_changes_do_not_rewrite_prefix(self):
        pool = FactorPool(self.root)
        factor = pool._get_factor("composite_alpha_core")
        items = bars(SYMBOL)["items"]
        values = [pool._compute_factor_values(factor, build_series_map(rows)[1])
                  for rows in (items[:100], items)]
        self.assertIsNotNone(values[0][-1])
        self.assertEqual(values[0], values[1][:100])

    def test_purge_and_constant_factor_no_fake_spread(self):
        series = build_series_map(bars(SYMBOL)["items"])[1]
        prices = series["close"]
        report = validate_series(prices, prices, horizon=20)
        self.assertEqual(report["purged_samples"], 20)
        split = int(.7 * (len(prices) - 20))
        altered = prices[:split] + prices[split:][::-1]
        self.assertEqual(report["in_sample_ic"], validate_series(prices, altered, horizon=20)["in_sample_ic"])
        self.assertIsNone(validate_series([1] * len(prices), prices)["top_bottom_spread_pct"])

    def test_invalid_history_and_weights(self):
        pool = FactorPool(self.root, history_reader=lambda _: bars("000001.SZ"))
        with self.assertRaises(FactorError):
            pool.validate_factor(CODES[0], SYMBOL)
        for mode in ("ic", "unknown"):
            with self.assertRaises(FactorError):
                pool.create_composite({"weight_mode": mode, "components": CODES})
        with self.assertRaises(FactorError):
            build_series_map(bars(SYMBOL)["items"][::-1])

    def test_valuation_and_period_alignment(self):
        valuation = compute_valuation_scenarios({"last_price": "10", "pe_ttm": "20", "pb": "2"}, None)
        self.assertEqual(len(valuation["methods"]), 2)
        for m in valuation["methods"]:
            self.assertEqual([x["implied_value_cny"] for x in m["scenarios"]], ["8.50", "10.00", "11.50"])
        self.assertIsNone(compute_valuation_scenarios({"last_price": "10", "pe_ttm": "-1"}, None))
        metrics = compute_financial_quality({"items": [{"period_end": "2025-12-31", "parent_holder_net_profit": "2"}]},
                                            None, {"items": [{"period_end": "2024-12-31", "act_cash_flow_net": "5"}]})
        self.assertIsNone(metrics["ocf_to_net_profit"])

    def test_plan_malformed_incomplete_duplicate_and_provider_gates(self):
        model = Mock()
        for answer in ({"answer": '{"tool_ids":["a_quote"]}', "incomplete": True},
                       {"answer": '{"tool_ids":["a_quote","a_quote"]}'},
                       {"answer": '{"tool_ids":["a_valuation"]}'},
                       {"answer": '{"tool_ids":["a_quote"],"tool_ids":["a_quote"]}'}):
            model.generate_research.return_value = answer
            self.assertEqual(_plan("报价", [SYMBOL], {"a_quote": ""}, model, "legacy", uuid4),
                             (["a_quote"], "planner:fallback"))

    def test_replan_is_deterministic_and_bounded(self):
        live, model = Mock(), Mock()
        live.status.return_value = {"public_ashare_standby": True}
        live.query.return_value = QUOTE
        for actions, count in ((["a_quote"], 3), (["a_quote", "a_daily", "a_income", "a_balance"], 5)):
            model.generate_research.return_value = {"answer": json.dumps({"tool_ids": actions})}
            with patch("beyondprice.ai_public_tools.sleep"):
                facts, trace = collect_public_tools(live, [SYMBOL], "分析估值", model, "legacy", uuid4)
            self.assertEqual(live.query.call_count, count)
            self.assertEqual(model.generate_research.call_count, 1)
            self.assertEqual(facts[0]["id"], "E1")
            self.assertIn("ledger:fallback_gap", trace)
            model.reset_mock()
            live.reset_mock()

    def test_report_throttle_and_stale_rejection(self):
        live = Mock()
        live.status.return_value = {"hithink_market": True}
        live.query.side_effect = [QUOTE, {**bars(SYMBOL), "stale": True}, {}, {}, {}]
        with patch("beyondprice.ai_research.monotonic", return_value=1), patch("beyondprice.ai_research.sleep") as wait:
            facts, trace, pack = _collect_report_evidence(live, SYMBOL)
        self.assertEqual(live.query.call_count, 5)
        self.assertEqual(wait.call_count, 4)
        self.assertTrue(all(call.args[0] >= 1 for call in wait.call_args_list))
        self.assertIsNone(pack["technical_risk"])
        self.assertIn("a_daily:600000.SH:no_evidence", trace)
        self.assertEqual(facts[0]["source"], QUOTE["source"])

    def test_no_sixth_tool_or_model_after_empty_report(self):
        live, models, macro = Mock(), Mock(), Mock()
        live.status.return_value = {"hithink_market": False}
        live.query.return_value = {}
        app = AiResearch(self.root, live, models, global_context=macro)
        with self.assertRaises(ResearchProblem) as error:
            app.run(dict(symbol=SYMBOL, question="大盘", profile_id="legacy", mode="report", turn_id=uuid4().hex))
        self.assertEqual(error.exception.code, "AI_RESEARCH_NO_EVIDENCE")
        self.assertEqual(live.query.call_count, 5)
        macro.read.assert_not_called()
        models.generate_research.assert_not_called()
        with closing(app._db()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ai_report_reservations").fetchone()[0], 0)

    def test_non_desktop_does_not_create_factor_store(self):
        server, _ = create_server(self.root / "db.sqlite3", 0)
        self.addCleanup(server.server_close)
        self.assertFalse((self.root / "factors.sqlite3").exists())

    def test_factor_http_validation_and_model_rejection(self):
        server, _ = create_server(self.root / "db.sqlite3", 0, desktop_only=True)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        port = server.server_port
        for action, body, expected in (
            ("mine", {"profile_id": "legacy", "symbol": SYMBOL}, 403),
            ("mine", {"symbol": SYMBOL}, 403),
            ("validate", {"symbol": SYMBOL, "code": CODES[0], "horizon": True}, 422),
            ("validate", {"symbol": SYMBOL, "code": CODES[0], "horizon": "5"}, 422),
            ("composite", {"components": CODES, "weight_mode": "ic"}, 422),
            ("composite", {"components": [CODES[0], {"code": CODES[1], "weight": None}]}, 422),
            ("", {"name": "fixture", "code": "ab", "expression": "ma(close,-1)"}, 422),
            ("", {"name": "fixture", "code": "ab", "expression": "close"}, 200),
        ):
            with self.subTest(action=action, body=body), closing(HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
                conn.request("POST", "/api/v1/factors" + ("/" + action if action else ""), json.dumps(body),
                             {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json"})
                response = conn.getresponse()
                self.assertEqual(response.status, expected, response.read())


if __name__ == "__main__":
    unittest.main()
