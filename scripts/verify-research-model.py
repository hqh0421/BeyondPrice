"""Synthetic deterministic model tests; never opens network connections."""
import sys
import unittest
from pathlib import Path
from decimal import Decimal as D
from copy import deepcopy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.data import research_model as m


def payload(industry="manufacturing"):
    history = {"year": 2024, "period_end": "2024-12-31", "disclosed_date": "2025-03-01",
               "shares": "100", "equity": "5000", "revenue": "10000", "net_income": "300",
               "cash": "100", "debt": "100", "minority_interest": "0", "preferred_equity": "0",
               "non_operating_assets": "0", "nwc": "100", "normalized_net_income": "300",
               "risk_weighted_assets": "5000", "cet1_capital": "1000",
               **dict.fromkeys(m.ANCHORS[industry], "100")}
    if industry == "bank":
        history["earning_assets"] = "10000"
    if industry == "resources":
        history["reserves"] = "2000"
    assumptions = {case: {spec.key: spec.values[1] for spec in m._schema(industry)} for case in m.SCENARIOS}
    for a in assumptions.values():
        if "net_interest_expense" in a:
            a["net_interest_expense"] = "10"
        if "closure_cost" in a:
            a["closure_cost"] = "100"
    return {"symbol": "EXAMPLE", "industry": industry, "currency": "USD", "synthetic": True,
            "as_of": "2025-04-01", "price": "20", "price_date": "2025-04-01",
            "history": [history], "assumptions": assumptions}


class Tests(unittest.TestCase):
    def test_all_industries(self):
        for industry in m.INDUSTRIES:
            with self.subTest(industry=industry):
                p = payload(industry)
                result = m.evaluate(p)
                self.assertEqual(result, m.evaluate(p))
                self.assertEqual([row["year"] for row in result["scenarios"][1]["years"]], [2025,2026,2027])
                absolute = result["valuation"]["absolute"]["base"]
                self.assertIn(absolute["status"], ("ready", "partial"))
                self.assertIsNotNone(absolute["equity_value"])
                self.assertEqual(result["history_origin"], "synthetic_example")
    def test_manufacturing_arithmetic(self):
        result = m.evaluate(payload())
        y1 = result["scenarios"][1]["years"][0]
        self.assertEqual(D(y1["revenue"]), D(100)*D("1.08")*D(100)*D(".99"))
        self.assertEqual(D(y1["fcff"]), D(y1["nopat"])+D(y1["da"])-D(y1["capex"])-D(y1["delta_nwc"]))
    def test_missing_anchors_and_assumptions(self):
        p = payload(); p["assumptions"] = {}
        p["history"][0].pop("output_volume")
        result = m.evaluate(p)
        self.assertTrue(all(case["status"] == "blocked" for case in result["scenarios"]))
        self.assertIsNone(result["valuation"]["absolute"]["base"]["per_share"])
    def test_bridge_missing(self):
        p = payload(); p["history"][0].pop("minority_interest")
        absolute = m.evaluate(p)["valuation"]["absolute"]["base"]
        self.assertEqual(absolute["status"], "partial")
        self.assertIsNone(absolute["per_share"])
    def test_terminal_guard(self):
        p = payload(); p["assumptions"]["base"]["terminal_growth"] = ".1"
        self.assertEqual(m.evaluate(p)["valuation"]["absolute"]["base"]["status"], "blocked")
    def test_bank_negative_income(self):
        p = payload("bank"); p["assumptions"]["base"]["net_interest_margin"] = "-0.1"
        self.assertEqual(m.evaluate(p)["scenarios"][1]["status"], "blocked")
    def test_resource_exhaustion(self):
        p = payload("resources"); p["history"][0]["reserves"] = "200"
        self.assertEqual(m.evaluate(p)["scenarios"][1]["status"], "blocked")
    def test_bank_capital_shortfall(self):
        p = payload("bank"); p["history"][0]["cet1_capital"] = "1"
        self.assertEqual(m.evaluate(p)["valuation"]["absolute"]["base"]["status"], "blocked")
    def test_relative_comparables(self):
        p = payload(); p["peers"] = [
            {"symbol": "PEER"+str(i), "industry": "manufacturing", "currency": "USD", "year": 2024,
             "basis":"reported", "price_date":"2025-04-01","disclosed_date":"2025-03-01",
             "synthetic":True,"market_cap":str(i*100),"net_income":"100"} for i in range(1,4)]
        r=m.evaluate(p)["valuation"]["relative"]
        self.assertEqual(r["status"],"ready"); self.assertEqual(r["multiples"]["median"],"2")
        p["peers"][0]["disclosed_date"]="2025-05-01"
        self.assertEqual(m.evaluate(p)["valuation"]["relative"]["status"],"blocked")
    def test_fiscal_calendar_mismatch(self):
        p=payload(); p["history"][0]["period_end"]="2025-01-31"
        self.assertEqual(m.evaluate(p)["history"][0]["year"],2024)
    def test_duplicate_period(self):
        p=payload(); older=deepcopy(p["history"][0]); older["year"]=2023
        p["history"].append(older)
        with self.assertRaises(ValueError): m.evaluate(p)
    def test_cutoff_guard(self):
        p=payload(); p["history"][0]["disclosed_date"]="2025-05-01"
        with self.assertRaises(ValueError): m.evaluate(p)
    def test_actual_future_guard(self):
        p=payload(); p["synthetic"]=False; p["as_of"]="2197-01-01"
        with self.assertRaises(ValueError): m.evaluate(p)
    def test_invalid_numbers(self):
        for bad in (True,"NaN","Infinity","1e99",1.1):
            p=payload(); p["history"][0]["shares"]=bad
            with self.subTest(bad=bad), self.assertRaises(ValueError): m.evaluate(p)
    def test_no_default_real_forecast(self):
        p=payload(); p["synthetic"]=False; p["assumptions"]={}
        result=m.evaluate(p)
        self.assertEqual(result["history_origin"],"caller_provided")
        self.assertTrue(all(case["status"]=="blocked" for case in result["scenarios"]))


if __name__ == "__main__": unittest.main(verbosity=2)
