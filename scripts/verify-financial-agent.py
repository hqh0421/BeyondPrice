"""Actual Qianzhi SDK integration, synthetic evidence and loopback-only model tests."""
import json
import os
from decimal import Decimal
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from beyondprice.agent_research import ResearchBudget, AgentBudgetError, configured_price, harness_available, recommend_agent_mode, run_deep, SDK_VERSION
from beyondprice.ai_public_tools import collect_public_tools, plan_report_tools
from beyondprice.data.research_sources import ResearchSources
from beyondprice.model_settings import ModelSettingsError


class Planner:
    def __init__(self, answers=None):
        self.answers = list(answers or [])
        self.calls = []
    def generate_research(self, profile, messages, call_id, **scope):
        self.calls.append((call_id, messages))
        response = self.answers.pop(0) if self.answers else {"tool_ids": ["a"]}
        if isinstance(response, Exception): raise response
        if isinstance(response, str): return {"answer": response}
        return {"answer": json.dumps(response)}


def fact(tool):
    return {"kind":"filed_fact","field":tool,"unit":"USD","period_end":"2025-12-31","as_of":"2026-02-28","value":"1","symbol":"AAPL"}


class BudgetCases(unittest.TestCase):
    def setUp(self):
        self.assertTrue(harness_available(), "Install pinned actual qianzhi-harness 0.4.0.dev6")
    def loop(self, required, responses=None, failed=(), defaults=(), price=None, menu_names="abcde"):
        menu={n:"Read "+n for n in menu_names}
        planner=Planner(responses);budget=ResearchBudget("a"*32,price=price);rows=[];tool_calls=[]
        def execute(name):
            self.assertNotIn(name,tool_calls);tool_calls.append(name)
            data=[] if name in failed else [fact(name)];rows.extend(data)
            return data,"ok" if data else "no_evidence"
        trace=run_deep(menu=menu,required=required,defaults=defaults,question="Financial research",symbol="AAPL",models=planner,profile="b"*32,scope={},budget=budget,execute=execute,evidence=rows)
        return budget,planner,tool_calls,rows,trace
    def test_01_single_fact_no_extra_round(self):
        b,p,t,r,_=self.loop(["a"],[{"tool_ids":["a"]}]);self.assertEqual((b.rounds,t,len(p.calls)),(1,["a"],1));self.assertFalse(b.missing);self.assertEqual((b.verification_ok,b.verification_termination,b.stop),(True,"verified","coverage_ready"))
    def test_02_two_facts_first_round(self):
        b,p,t,r,_=self.loop(["a","b"],[{"tool_ids":["a","b"]}]);self.assertEqual((b.rounds,t),(1,["a","b"]))
    def test_03_three_requirements_replans(self):
        b,p,t,r,_=self.loop(["a","b","c"],[{"tool_ids":["a","b"]},{"tool_ids":["c"]}]);self.assertEqual((b.rounds,t,len(p.calls)),(2,["a","b","c"],2));self.assertIn('"tool":"a"',p.calls[1][1][1]["content"])
    def test_04_four_requirements(self):
        b,p,t,r,_=self.loop(list("abcd"),[{"tool_ids":["a","b"]},{"tool_ids":["c","d"]}]);self.assertEqual((b.rounds,t),(2,list("abcd")))
    def test_05_five_requirements_global_cap(self):
        b,p,t,r,_=self.loop(list("abcde"),[{"tool_ids":["a","b"]},{"tool_ids":["c","d"]}]);self.assertEqual((b.rounds,t),(3,list("abcde")));self.assertLessEqual(len(p.calls),3)
    def test_06_six_requirements_no_sixth_call(self):
        b,p,t,r,_=self.loop(list("abcdef"),[{"tool_ids":["a","b"]},{"tool_ids":["c","d"]},{"tool_ids":["e","f"]}],menu_names="abcdef");self.assertEqual(len(t),5);self.assertEqual(b.missing,["f"]);self.assertEqual((b.verification_ok,b.verification_termination,b.stop),(False,"stopped","budget_or_tools_exhausted"))
    def test_07_failed_tool_no_repeat(self):
        b,p,t,r,_=self.loop(["a"],[{"tool_ids":["a"]},{"tool_ids":["b"]}],failed=["a"],defaults=["b"]);self.assertEqual(t,["a","b"]);self.assertEqual(b.missing,["a"]);self.assertEqual(b.tools["a"],"no_evidence");self.assertEqual((b.verification_ok,b.verification_termination,b.stop),(False,"stopped","unresolved_required_evidence"))
    def test_08_unknown_rejected_and_no_replan_charge(self):
        b,p,t,r,_=self.loop(["a","b","c"],[{"tool_ids":["evil"]}]);self.assertEqual(t,list("abc"));self.assertEqual(len(p.calls),1);self.assertTrue(b.planner_disabled)
    def test_09_duplicate_rejected(self):
        b,p,t,r,_=self.loop(["a","b","c"],[{"tool_ids":["a","a"]}]);self.assertEqual(len(p.calls),1);self.assertEqual(t,list("abc"))
    def test_10_invalid_json_rejected(self):
        b,p,t,r,_=self.loop(["a","b","c"],["not json"]);self.assertEqual(len(p.calls),1);self.assertEqual(t,list("abc"))
    def test_11_timeout_no_duplicate_paid_plan(self):
        b,p,t,r,_=self.loop(["a","b","c"],[ModelSettingsError("timeout")]);self.assertEqual(len(p.calls),1);self.assertEqual(t,list("abc"))
    def test_12_duplicate_planning_result_rejected(self):
        b,p,t,r,_=self.loop(["a","b","c"],[{"tool_ids":["a","b"]},{"tool_ids":["a"]}]);self.assertEqual(t,list("abc"));self.assertTrue(b.planner_disabled)
    def test_13_input_budget(self):
        b=ResearchBudget("a"*32);self.assertIsNone(b.reserve_plan([{"role":"user","content":"x"*70000}]))
        with self.assertRaises(AgentBudgetError):b.reserve_final([{"role":"user","content":"x"*70000}])
    def test_14_final_exactly_once(self):
        b=ResearchBudget("a"*32);msg=[{"role":"user","content":"evidence"}];b.reserve_final(msg)
        with self.assertRaises(AgentBudgetError):b.reserve_final(msg)
    def test_15_price_guard_no_paid_dispatch(self):
        b,p,t,r,_=self.loop(["a","b","c"],price=(Decimal(100),Decimal(100),Decimal("0.01")));self.assertEqual(len(p.calls),0)
        with self.assertRaises(AgentBudgetError):b.reserve_final([{"role":"user","content":"x"}])
    def test_16_price_reserve_shared(self):
        b,p,t,r,_=self.loop(["a","b","c"],[{"tool_ids":["a","b"]},{"tool_ids":["c"]}],price=(Decimal(1),Decimal(2),Decimal("1")));b.reserve_final([{"role":"user","content":"x"}]);self.assertGreater(b.cost_reserved,0);self.assertLessEqual(b.cost_reserved,Decimal(1));self.assertEqual(b.metadata()["currency_budget"]["basis"],"configured_upper_tariff")
    def test_17_price_scope_mismatch(self):
        obj={"profile_id":"b"*32,"model_revision":"c"*32,"input_cny_per_million":"1","output_cny_per_million":"2","max_cny":"0.10"}
        with patch.dict(os.environ,{"BP_RESEARCH_DEEP_PRICE":json.dumps(obj)}):
            self.assertIsNotNone(configured_price("b"*32,"c"*32))
            with self.assertRaises(AgentBudgetError):configured_price("b"*32,"d"*32)
    def test_18_conflicting_comparable_facts(self):
        b=ResearchBudget("a"*32);rows=[];planner=Planner([{"tool_ids":["a","b"]},{"tool_ids":["c"]}])
        def execute(name):
            data=[dict(fact("revenue"),value="1" if name=="a" else "2")] if name in "ab" else [];rows.extend(data);return data,"ok" if data else "no_evidence"
        run_deep(menu={x:x for x in "abc"},required=["a","b"],defaults=["c"],question="revenue",symbol="AAPL",models=planner,profile="b"*32,scope={},budget=b,execute=execute,evidence=rows)
        self.assertEqual(b.conflicts,["revenue"]);self.assertGreaterEqual(b.rounds,2)
    def test_19_fast_direct_one_tool(self):
        class Live:
            def __init__(self):self.calls=[]
            def status(self):return {"public_ashare_standby":True,"hithink_market":False}
            def query(self,a,s):self.calls.append((a,s));return {}
        src=Live();planner=Planner()
        with patch("beyondprice.ai_public_tools._project",return_value=[fact("price")]):
            data,trace=collect_public_tools(src,["600519.SH"],"price",planner,"b"*32,lambda:"call",fast=True)
        self.assertEqual(src.calls,[("a_quote","600519.SH")]);self.assertEqual(planner.calls,[]);self.assertIn("planner:direct",trace);self.assertTrue(data)
    def test_20_standard_once(self):
        menu={"a_quote":"quote","a_daily":"daily"};planner=Planner([{"tool_ids":["a_quote"]}]);order,method=plan_report_tools("price",["600519.SH"],menu,planner,"b"*32,lambda:"plan")
        self.assertEqual(len(planner.calls),1);self.assertEqual(method,"planner:model");self.assertIn("a_quote",order)

    def test_21_auto_single_fact(self):
        self.assertEqual(recommend_agent_mode("AAPL revenue", {"status":"us_report","symbol":"AAPL"})["mode"],"fast")
    def test_22_auto_complex_report(self):
        self.assertEqual(recommend_agent_mode("AAPL deep research annual quarterly filings", {"status":"us_report","symbol":"AAPL"})["mode"],"deep")
    def test_23_auto_does_not_silently_deep_without_sdk(self):
        with patch("beyondprice.agent_research.harness_available",return_value=False):
            self.assertEqual(recommend_agent_mode("AAPL deep research", {"status":"us_report","symbol":"AAPL"})["mode"],"standard")
    def test_24_auto_ambiguity_and_analysis_standard(self):
        self.assertEqual(recommend_agent_mode("Compare AAPL and MSFT", {"status":"ambiguous"})["mode"],"standard")
        self.assertEqual(recommend_agent_mode("AAPL revenue trend analysis", {"status":"us_report","symbol":"AAPL"})["mode"],"standard")


    def test_25_wrong_sdk_version_fails_closed_before_dispatch(self):
        planner = Planner()
        budget = ResearchBudget("a" * 32)
        def execute(_):
            self.fail("unavailable SDK must not dispatch data tools")
        with patch("beyondprice.agent_research.version", return_value="0.2.0"):
            self.assertFalse(harness_available())
            with self.assertRaises(AgentBudgetError):
                run_deep(menu={"a": "read"}, required=["a"], defaults=["a"],
                         question="revenue", symbol="AAPL", models=planner,
                         profile="b"*32, scope={}, budget=budget,
                         execute=execute, evidence=[])
        self.assertFalse(planner.calls)
        self.assertFalse(budget.tools)

    def test_26_native_sdk_rounds_and_model_scope(self):
        from importlib.metadata import version
        from qianzhi_harness import run_verify_refine
        self.assertEqual(version("qianzhi-harness"), SDK_VERSION)
        scope = {"context_limit": 65536, "model_revision": "c" * 32}
        calls, evidence = [], []
        class ScopedPlanner(Planner):
            def generate_research(self, profile, messages, call_id, **options):
                calls.append((profile, call_id, options))
                return super().generate_research(profile, messages, call_id, **options)
        def execute(name):
            row = fact(name)
            evidence.append(row)
            return [row], "ok"
        budget = ResearchBudget("a"*32)
        with patch("qianzhi_harness.run_verify_refine", wraps=run_verify_refine) as actual:
            trace = run_deep(menu={n:n for n in "abcd"}, required=list("abc"),
                             defaults=[], question="revenue", symbol="AAPL",
                             models=ScopedPlanner([{"tool_ids":["a","b"]},{"tool_ids":["c"]}]),
                             profile="b"*32, scope=scope, budget=budget,
                             execute=execute, evidence=evidence)
        actual.assert_awaited_once()
        self.assertEqual(actual.await_args.kwargs["max_rounds"], 3)
        self.assertEqual(budget.rounds, 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len({call[1] for call in calls}), 2)
        for profile, _, options in calls:
            self.assertEqual(profile, "b"*32)
            self.assertEqual(options, {"output_mode":"planner", **scope})
        self.assertIn(f"sdk:qianzhi-harness:{SDK_VERSION}", trace)
        self.assertEqual(budget.metadata()["sdk_version"], SDK_VERSION)
        self.assertEqual(budget.metadata()["verification_termination"], "verified")
        self.assertIs(budget.metadata()["verification_ok"], True)

    def test_27_all_missing_never_verified(self):
        b,p,t,r,trace=self.loop(["a"], failed=["a"], menu_names="a")
        self.assertEqual((len(p.calls),t,r,b.rounds),(0,["a"],[],1))
        self.assertEqual((b.verification_ok,b.verification_termination,b.stop),(False,"stopped","budget_or_tools_exhausted"))
        self.assertIn("agent:stop:budget_or_tools_exhausted",trace)
        self.assertNotIn("agent:stop:coverage_ready",trace)

    def test_28_round_budget_conflict_never_verified(self):
        b=ResearchBudget("a"*32);rows=[];calls=[]
        planner=Planner([{"tool_ids":["a","b"]},{"tool_ids":["c"]},{"tool_ids":["d"]}])
        def execute(name):
            calls.append(name)
            data=[dict(fact("revenue"),value="1" if name=="a" else "2")] if name in "ab" else [fact(name)]
            rows.extend(data)
            return data,"ok"
        trace=run_deep(menu={x:x for x in "abcdef"},required=["a","b"],defaults=[],question="revenue",
                       symbol="AAPL",models=planner,profile="b"*32,scope={},budget=b,execute=execute,evidence=rows)
        self.assertEqual((b.rounds,calls,b.conflicts),(3,list("abcd"),["revenue"]))
        self.assertEqual((b.verification_ok,b.verification_termination,b.stop),(False,"stopped","round_budget_exhausted"))
        self.assertIn("agent:stop:round_budget_exhausted",trace)

    def test_29_pending_result_unknown_and_final_verified_in_checkpoint(self):
        b=ResearchBudget("a"*32);checkpoints=[];b.on_checkpoint=lambda state:checkpoints.append(dict(state))
        evidence=[]
        def execute(name):
            r=[fact(name)];evidence.extend(r);return r,"ok"
        b.checkpoint()
        run_deep(menu={"a":"read"}, required=["a"], defaults=[], question="revenue",
                 symbol="AAPL", models=Planner(), profile="b"*32, scope={}, budget=b, execute=execute,evidence=evidence)
        self.assertIsNone(checkpoints[0]["verification_ok"])
        self.assertIsNone(checkpoints[0]["verification_termination"])
        self.assertEqual((checkpoints[-1]["verification_ok"],checkpoints[-1]["verification_termination"]),(True,"verified"))


if __name__=="__main__":unittest.main(verbosity=2)
