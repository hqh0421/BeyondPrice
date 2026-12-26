"""Offline SEC and macro adapter acceptance using synthetic response fixtures."""
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
import json
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.data import research_sources as s

TODAY=date(2025,4,1)
NOW=datetime(2025,4,1,tzinfo=timezone.utc)
CIK=12345
ACC="0000012345-25-000001"
FACT={"start":"2024-01-01","end":"2024-12-31","filed":"2025-03-01","accn":ACC,"fy":2024,"fp":"FY","form":"10-K","val":1000}
def fixture(facts=None):
    return {"cik":CIK,"entityName":"Example","facts":{"us-gaap":facts or {
        "RevenueFromContractWithCustomerExcludingAssessedTax":{"units":{"USD":[FACT]}},
        "NetIncomeLoss":{"units":{"USD":[dict(FACT,val=100)]}},
        "ProfitLoss":{"units":{"USD":[dict(FACT,val=999)]}},
        "CommonStockSharesOutstanding":{"units":{"shares":[{k:v for k,v in dict(FACT,val=200).items() if k!="start"}]}}
    }}}
def response(obj):
    return s._Response(json.dumps(obj).encode(), "2025-04-01T00:00:00Z")
def submit():
    return {"cik":str(CIK),"tickers":["EXAMPLE"],"filings":{"recent":{"accessionNumber":[ACC],"filingDate":["2025-03-01"],"reportDate":["2024-12-31"],"form":["10-K"],"primaryDocument":["annual.htm"]}}}

class Tests(unittest.TestCase):
    def test_sec_original_full_year(self):
        out=s.parse_sec_companyfacts("EXAMPLE",fixture(),as_of=TODAY)
        self.assertEqual(len(out["history"]),1); self.assertEqual(out["history"][0]["net_income"],"100")
        self.assertEqual(out["history"][0]["shares"],"200")
        self.assertTrue(all(e["origin"]=="user_import_unverified" for e in out["evidence"]))
        self.assertTrue(all(e["url"].startswith("https://www.sec.gov/Archives/edgar/data/12345/") for e in out["evidence"]))
    def test_no_aggregate_profit(self):
        facts=fixture()["facts"]["us-gaap"]; facts.pop("NetIncomeLoss")
        self.assertNotIn("net_income",s.parse_sec_companyfacts("EXAMPLE",fixture(facts),as_of=TODAY)["history"][0])
    def test_no_future_filed(self):
        self.assertFalse(s.parse_sec_companyfacts("EXAMPLE",fixture(),as_of=date(2025,2,1))["history"])
    def test_wrong_issuer(self):
        with self.assertRaises(ValueError): s.parse_sec_companyfacts("EXAMPLE",fixture(),as_of=TODAY,expected_cik=1)
    def test_conflicting_preferred_tag(self):
        facts=fixture()["facts"]["us-gaap"]
        facts["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]=[FACT,dict(FACT,val=999)]
        facts["Revenues"]={"units":{"USD":[dict(FACT,val=888)]}}
        self.assertNotIn("revenue",s.parse_sec_companyfacts("EXAMPLE",fixture(facts),as_of=TODAY)["history"][0])
    def test_amendment_gap(self):
        sub=submit()
        for key,value in zip(("accessionNumber","filingDate","reportDate","form","primaryDocument"),("0000012345-25-000002","2025-03-15","2024-12-31","10-K/A","amended.htm")):
            sub["filings"]["recent"][key].append(value)
        out=s.parse_sec_companyfacts("EXAMPLE",fixture(),as_of=TODAY,expected_cik=CIK,submissions=sub)
        self.assertFalse(out["history"])
    def test_quarterly_reports_keep_single_quarter_versus_year_to_date(self):
        report = "2025-06-30"
        filed = "2025-07-29"
        cutoff = date(2025, 8, 1)
        accession = "0000012345-25-000003"
        metadata = [
            {"accession": accession, "form": "10-Q", "report_date": report,
             "as_of": filed, "url": "https://www.sec.gov/Archives/edgar/data/12345/annualq.htm"},
        ]
        row = dict(FACT, start="2025-04-01", end=report, filed=filed, accn=accession, fp="Q2", fy=2025, form="10-Q")
        quarter = dict(row, val=33)
        cum = dict(row, start="2025-01-01", val=59)
        bogus = [
            dict(quarter, val=88, end="2025-03-31"),
            dict(quarter, val=99, dimensions={"name": "business"}),
            dict(quarter, val=100, filed="2025-07-28"),
            dict(quarter, val=101, accn="0000012345-25-000010"),
        ]
        cash_snapshot = {k: v for k, v in dict(row, val=98).items() if k != "start"}
        facts = {
            "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [cum, quarter, *bogus]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [dict(cum, val=8)]}},
            "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [cash_snapshot]}},
        }
        out = s._quarterly_evidence(facts, metadata)
        self.assertEqual({(e["field"], e["period_basis"], e["value"]) for e in out}, {
            ("revenue", "standalone_quarter", "33"), ("revenue", "fiscal_ytd", "59"),
            ("ocf", "fiscal_ytd", "8"), ("cash", "period_end_snapshot", "98"),
        })
        self.assertTrue(all(e["filing_date"] == filed and e["accession"] == accession for e in out))
        metadata = [{**metadata[0], "accession": "0000012345-25-000009", "form": "10-Q/A",
                     "as_of": cutoff.isoformat()}, *metadata]
        self.assertEqual(s._quarterly_evidence(facts, metadata), [])

    def test_current_online_mock_and_cache(self):
        urls=[]
        def download(url,*args):
            urls.append(url)
            self.assertTrue(s._allowed_request("sec_tickers",url) or s._allowed_request("sec_submissions",url) or s._allowed_request("sec_facts",url))
            data={"0":{"ticker":"EXAMPLE","cik_str":CIK}} if url==s._SEC_TICKERS else (submit() if url.startswith(s._SEC_SUBMISSIONS) else fixture())
            return json.dumps(data).encode()
        client=s.ResearchSources(user_agent="Example qa@example.invalid",download=download,utcnow=lambda:NOW)
        with patch.object(s._TRAFFIC,"attempt",return_value=None):
            first=client.us_company("EXAMPLE")
            self.assertEqual(first,client.us_company("EXAMPLE"))
        self.assertEqual(len(urls),3)
        self.assertTrue(all(e["retrieved_at"]=="2025-04-01T00:00:00Z" and e["origin"]=="sec_live" for e in first["evidence"]))
    def test_identity_and_historical_gate(self):
        def forbidden(*args): self.fail("network unexpectedly called")
        client=s.ResearchSources(download=forbidden,utcnow=lambda:NOW)
        self.assertFalse(client.us_company("EXAMPLE")["history"])
        client=s.ResearchSources(user_agent="Example qa@example.invalid",download=forbidden,utcnow=lambda:NOW)
        self.assertFalse(client.us_company("EXAMPLE",as_of="2025-03-01")["history"])
        self.assertFalse(s._allowed_request("sec_facts","https://data.sec.gov.evil/api/xbrl/companyfacts/CIK0000012345.json"))
    def test_bls_no_future_observations(self):
        rows=[{"year":"2025","period":"M04","value":"100"},{"year":"2025","period":"M03","value":"110"},{"year":"2024","period":"M03","value":"100"}]
        r=s._bls(response({"status":"REQUEST_SUCCEEDED","Results":{"series":[{"seriesID":s._CPI_SERIES,"data":rows}]}}),s._CPI_SERIES,TODAY)
        self.assertEqual(len(r),2); self.assertEqual(r[1]["value"],"10.0"); self.assertIsNone(r[0]["release_date"])
    def test_wb_latest_and_future_metadata(self):
        values=[{"countryiso3code":"CHN","indicator":{"id":"NY.GDP.MKTP.KD.ZG"},"date":"2024","value":5},
                {"countryiso3code":"CHN","indicator":{"id":"NY.GDP.MKTP.KD.ZG"},"date":"2025","value":6}]
        data=[{"lastupdated":"2025-03-01"},values]
        r=s._world_bank(response(data),TODAY)
        self.assertEqual(len(r),1); self.assertIn("locations=CN",r[0]["url"]); self.assertEqual(r[0]["value"],"5")
        data[0]["lastupdated"]="2025-05-01"
        self.assertFalse(s._world_bank(response(data),TODAY))
    def test_xml_guard(self):
        with self.assertRaises(ValueError): s._xml(b'<!DOCTYPE root [<!ENTITY x "foo">]><root>&x;</root>')
    def test_nbs_link_only_future_period(self):
        title="2025\u5e743\u6708\u4efd\u5168\u56fd\u5c45\u6c11\u6d88\u8d39\u4ef7\u683c"
        xml=f"<rss><channel><item><title>{title}</title><link>https://www.stats.gov.cn/sj/zxfb/202504/t20250401_123456.html</link><pubDate>2025-04-01 00:00:00</pubDate></item></channel></rss>"
        r=s._nbs(s._Response(xml.encode(),"2025-04-01T00:00:00Z"),TODAY)
        self.assertEqual(len(r),1); self.assertEqual(r[0]["kind"],"release_index"); self.assertEqual(r[0]["observation_period"],"2025-03")
        self.assertFalse(s._nbs(s._Response(xml.replace("2025\u5e743\u6708","2025\u5e745\u6708").encode(),"2025-04-01T00:00:00Z"),TODAY))
    def test_transport_size_fail_closed(self):
        client=s.ResearchSources(download=lambda *args: b"x"*(64*1024+1),utcnow=lambda:NOW)
        with patch.object(s._TRAFFIC,"attempt",return_value=None):
            with self.assertRaises(s._Unavailable): client._get("bls",s._BLS_API+s._CPI_SERIES,s.monotonic()+1)
    def test_treasury_fixture(self):
        atom="http://www.w3.org/2005/Atom"; meta="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"; field="http://schemas.microsoft.com/ado/2007/08/dataservices"
        xml=f'<feed xmlns="{atom}" xmlns:m="{meta}" xmlns:d="{field}"><entry><content><m:properties><d:NEW_DATE>2025-03-31T00:00:00</d:NEW_DATE><d:BC_10YEAR>4.2</d:BC_10YEAR></m:properties></content></entry></feed>'
        r=s._treasury(s._Response(xml.encode(),"2025-04-01T00:00:00Z"),TODAY,2025)
        self.assertEqual(r[0]["value"],"4.2")
    def test_macro_fail_closed(self):
        def fail(*args): raise OSError("offline")
        client=s.ResearchSources(download=fail,utcnow=lambda:NOW)
        with patch.object(s._TRAFFIC,"attempt",return_value=None):
            r=client.macro()
        self.assertFalse(r["point_in_time"]); self.assertFalse(r["evidence"]); self.assertTrue(r["warnings"])

if __name__=="__main__": unittest.main(verbosity=2)
