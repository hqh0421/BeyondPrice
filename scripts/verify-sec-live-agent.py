"""Validate two issuers with an isolated mock model and either fixture or live SEC data."""
from collections import Counter
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import argparse
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.data import research_sources as sec
from beyondprice.server import create_server

ISSUERS = {"AAPL": 320193, "MSFT": 789019}
SYMBOLS = {value: key for key, value in ISSUERS.items()}
OFFLINE = True
AGENT_MODE = "legacy"
MISSING_QUARTER = False
VALID_TYPES = ("sec_tickers", "sec_submissions", "sec_facts")


def fixture(url):
    if url == sec._SEC_TICKERS:
        return {str(i): {"ticker": symbol, "cik_str": cik} for i, (symbol, cik) in enumerate(ISSUERS.items())}
    cik = int(urlsplit(url).path.rsplit("/", 1)[1][3:13])
    symbol = SYMBOLS[cik]
    accession = f"{cik:010}-25-000001"
    early = f"{cik:010}-25-000002"
    event = f"{cik:010}-25-000003"
    if url.startswith(sec._SEC_SUBMISSIONS):
        return {"cik": str(cik), "tickers": [symbol], "filings": {"recent": {
            "accessionNumber": [event,early,accession], "filingDate": ["2025-08-01","2025-07-29","2025-03-01"],
            "reportDate": ["2025-07-29","2025-06-30","2024-12-31"], "form": ["8-K","10-Q","10-K"],
            "primaryDocument": ["event.htm","quarter.htm","annual.htm"]}}}
    fact = {"start": "2024-01-01", "end": "2024-12-31", "filed": "2025-03-01",
            "accn": accession, "fy": 2024, "fp": "FY", "form": "10-K"}
    values = {"RevenueFromContractWithCustomerExcludingAssessedTax": 1200000,
              "NetIncomeLoss": 12000, "NetCashProvidedByUsedInOperatingActivities": 32000}
    quarter = dict(fact,start="2025-04-01",end="2025-06-30",filed="2025-07-29",accn=early,fy=2025,fp="Q2",form="10-Q")
    return {"cik": cik, "entityName": "Synthetic fixture",
            "facts": {"us-gaap": {tag: {"units": {"USD": [{**fact, "val": value}] + ([] if MISSING_QUARTER else [
                {**quarter, "start": "2025-01-01" if tag.startswith("NetCash") else quarter["start"],
                  "val":value//3}])}} for tag, value in values.items()}}}


@contextmanager
def running(server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)


def request(port, path, payload, *, desktop=False, stream=False):
    origin = f"http://127.0.0.1:{port}"
    headers = {"Content-Type":"application/json", "Origin":origin}
    if desktop:
        headers["X-BeyondPrice-Desktop"] = "1"
    with closing(HTTPConnection("127.0.0.1", port, timeout=120)) as conn:
        conn.request("POST", path, json.dumps(payload).encode(), headers)
        res = conn.getresponse()
        data = [json.loads(row) for row in res] if stream and res.status == 200 else json.load(res)
        if res.status != 200:
            raise AssertionError((path,res.status,data.get("code"),data.get("message")))
    return data


def check():
    identity = ("BeyondPrice fixture@example.invalid" if OFFLINE else os.getenv("BP_SEC_USER_AGENT"))
    if not sec._sec_identity(identity):
        raise RuntimeError("SEC declaration is not configured.")

    upstream, model_calls = [], []
    active_turn = None
    def download(url, agent, maximum, timeout, deadline):
        kinds = [kind for kind in VALID_TYPES if sec._allowed_request(kind, url)]
        assert len(kinds) == 1
        assert agent == identity and (OFFLINE or "example.invalid" not in agent)
        upstream.append(kinds[0])
        if OFFLINE:
            return json.dumps(fixture(url)).encode()
        return sec._download(url, agent, maximum, timeout, deadline)

    sources = sec.ResearchSources(user_agent=identity, download=download)

    class MockModel(BaseHTTPRequestHandler):
        def log_message(self,*args): pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            prompt = json.loads(payload["messages"][-1]["content"])
            is_plan = "tool_ids" in payload["messages"][0]["content"]
            model_calls.append(("planner" if is_plan else "answer", prompt.get("symbols", []) or [prompt.get("symbol")]))
            if AGENT_MODE == "deep":
                with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as local:
                    local.request("GET", "/api/v1/ai-research/turn?turn_id=" + active_turn)
                    resp=local.getresponse(); assert resp.status==200
                    pending=json.load(resp); assert pending["state"]=="pending"
                    checkpoint=pending["agent_progress"]
                    assert checkpoint["rounds"]>=1 and checkpoint["model_plans"]>=1
                    assert checkpoint["final_calls"]==(0 if is_plan else 1)
                    if not is_plan:
                        expected = "stopped" if MISSING_QUARTER else "verified"
                        assert checkpoint["verification_termination"] == expected
                        assert checkpoint["verification_ok"] is (not MISSING_QUARTER)
                        quality = prompt["agent_evidence_quality"]
                        assert quality["verification_termination"] == expected
                        assert quality["verification_ok"] is (not MISSING_QUARTER)

            if is_plan:
                if AGENT_MODE == "deep":
                    attempted = {o["tool"] for o in prompt.get("observations", [])}
                    picks = [name for name in ("sec_filings", "sec_quarterly", "sec_financials") if name not in attempted][:2]
                    answer = json.dumps({"tool_ids":picks})
                else:
                    answer = '{"tool_ids":["sec_financials","sec_quarterly","sec_filings"]}'
            else:
                evidence = prompt["evidence"]
                hit = next(item for item in evidence if item["kind"] in ("filed_fact", "sec_quarterly_fact"))
                answer = "# 结论与分歧\n\n验证使用模拟模型，证据 [" + hit["id"] + "]。"
                if MISSING_QUARTER:
                    answer += "\n\nRequired quarterly evidence is missing. This is not complete coverage."
            self.send_response(200)
            if payload.get("stream"):
                self.send_header("Content-Type","text/event-stream")
                self.end_headers()
                for event in [{"choices":[{"index":0,"delta":{"content":answer},"finish_reason":"stop"}]},
                              {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":30,"total_tokens":130}}]:
                    self.wfile.write(("data: "+json.dumps(event)+"\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
            else:
                self.send_header("Content-Type","application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"model":"fixture","choices":[{"index":0,
                    "message":{"role":"assistant","content":answer},"finish_reason":"stop"}],
                    "usage":{"prompt_tokens":10,"completion_tokens":3,"total_tokens":13}}).encode())

    with running(ThreadingHTTPServer(("127.0.0.1",0),MockModel)) as model_port:
        def fixture_target(profile):
            parsed = urlsplit(profile["endpoint"])
            assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port == model_port
            return parsed, "127.0.0.1", model_port, "127.0.0.1"

        pod_temp = "/dev/shm" if Path("/dev/shm").is_dir() else None
        # Reuse the deployed code and SEC network route. Never open real databases,
        # model keys or explicit local references in the acceptance runner.
        env = {k: v for k, v in os.environ.items() if not k.startswith("BP_")}
        env["BP_DISABLE_WATCH_REFRESH"] = "1"
        with TemporaryDirectory(dir=pod_temp) as tmp, patch.dict(os.environ, env, clear=True), \
             patch("beyondprice.research_studio.ResearchSources",return_value=sources), \
             patch("beyondprice.model_settings._pinned_target",side_effect=fixture_target):
            server,_ = create_server(Path(tmp)/"verify.sqlite3",0,desktop_only=True)
            with running(server) as port:
                profile = request(port,"/api/v1/models/settings",{
                    "action":"save","provider":"openai_compatible","endpoint":f"http://127.0.0.1:{model_port}",
                    "model":"mock-acceptance","credential":"none","api_key":""})["last_saved_id"]
                for symbol, cik in ISSUERS.items():
                    question = f"美股 {symbol} 的年度财务、季报和最近重大公告"
                    intent = request(port,"/api/v1/ai-research/intent",
                        {"question":question,"hint":None,"report_tools":True})
                    assert (intent["status"],intent["symbol"]) == ("us_report",symbol)
                    path = "/api/v1/ai-research/stream"
                    if AGENT_MODE == "fast":
                        question = f"{symbol} 10-Q quarterly revenue"
                    args = dict(symbol="GENERAL",symbols=[], mode="report",report_tools=True,
                                profile_id=profile, turn_id=uuid4().hex,question=question)
                    if AGENT_MODE in ("fast", "standard"):
                        args["mode"] = "brief"
                        args.pop("report_tools")
                        args["agent_mode"] = AGENT_MODE
                    elif AGENT_MODE == "deep":
                        args["agent_mode"] = "deep"
                    active_turn = args["turn_id"]
                    terminal = request(port,path,args,stream=True)[-1]
                    assert terminal["type"] == "result", (symbol,terminal)
                    item = terminal["item"]
                    target_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                    facts = [e for e in item["evidence"] if e["kind"] == "filed_fact"]
                    quarters = [e for e in item["evidence"] if e["kind"] == "sec_quarterly_fact"]
                    filings = [e for e in item["evidence"] if e["kind"] == "sec_filing_index"]
                    if MISSING_QUARTER:
                        assert facts and not quarters and filings
                    else:
                        assert quarters if AGENT_MODE == "fast" else facts and quarters and filings
                        assert any(e["field"] == "revenue" and e["period_basis"] == "standalone_quarter" for e in quarters)
                        assert any(e["field"] == "ocf" and e["period_basis"] == "fiscal_ytd" for e in quarters)
                    assert all(row["url"].startswith(target_url) for row in facts + quarters + filings)
                    if AGENT_MODE != "fast":
                        assert {"revenue","ocf"} <= {e["field"] for e in facts}
                        assert any(e["value"] in ("10-K","10-K/A") for e in filings)
                        assert any(e["value"] in ("10-Q","10-Q/A") for e in filings)
                        assert any(e["value"] in ("8-K","8-K/A") for e in filings)
                        quarterly_state = "no_evidence" if MISSING_QUARTER else "ok"
                        assert {f"sec_financials:{symbol}:ok", f"sec_quarterly:{symbol}:{quarterly_state}", f"sec_filings:{symbol}:ok"} <= set(item["tool_trace"])
                    else:
                        assert not facts and not filings and f"sec_quarterly:{symbol}:ok" in item["tool_trace"]
                    assert item["quality_meta"]["studio_subject"] == symbol
                    if AGENT_MODE == "standard":
                        assert "planner:model" in item["tool_trace"], item["tool_trace"]
                    if AGENT_MODE == "deep":
                        b=item["quality_meta"]["agent_budget"]
                        assert b["sdk_version"]=="0.4.0.dev6" and b["rounds"]==2 and b["model_plans"]==2 and b["tools_attempted"]==3 and b["final_calls"]==1, (b,item["tool_trace"])
                        if MISSING_QUARTER:
                            assert b["missing_tools"] == ["sec_quarterly"] and not b["verification_ok"], b
                            assert b["verification_termination"] == "stopped" and b["stop"] == "unresolved_required_evidence", b
                            assert "agent:stop:coverage_ready" not in item["tool_trace"]
                            assert "agent:stop:unresolved_required_evidence" in item["tool_trace"]
                        else:
                            assert not b["missing_tools"] and b["verification_ok"] is True, b
                            assert b["verification_termination"] == "verified" and b["stop"] == "coverage_ready", b
                    repeats = len(model_calls), len(upstream)
                    assert request(port,path,args,stream=True)[-1]["item"]["id"] == item["id"]
                    assert repeats == (len(model_calls),len(upstream))
                    industry = "consumer" if symbol == "AAPL" else "software"
                    prepared = request(port,"/api/v1/research-studio",dict(action="company",symbol=symbol,industry=industry),desktop=True)
                    assert prepared["source_kind"] == "public_us"
                    print(f"{symbol} mode={AGENT_MODE} fiscal_years={len(prepared['result']['history'])} financial_facts={len(facts)} quarterly_facts={len(quarters)} filing_links={len(filings)} tools={1 if AGENT_MODE=='fast' else 3} replay=ok")
                expected_calls = {"answer":2, **({"planner":4} if AGENT_MODE=="deep" else {"planner":2} if AGENT_MODE!="fast" else {})}
                assert Counter(x[0] for x in model_calls) == expected_calls, model_calls
                assert Counter(upstream) == {"sec_tickers":1,"sec_facts":2,"sec_submissions":2}, upstream
    print(("fixture" if OFFLINE else "live SEC"), AGENT_MODE, "two issuers passed; external model calls=0")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fixture", action="store_true", help="Offline synthetic SEC data (default)")
    mode.add_argument("--live", action="store_true", help="Explicitly use SEC with BP_SEC_USER_AGENT; model stays mocked")
    parser.add_argument("--agent-mode", choices=("legacy","fast","standard","deep"), default="legacy")
    parser.add_argument("--missing-quarter", action="store_true", help="Fixture-only missing required quarterly evidence")
    args=parser.parse_args(); OFFLINE = not args.live; AGENT_MODE=args.agent_mode
    MISSING_QUARTER=args.missing_quarter
    if MISSING_QUARTER and (not OFFLINE or AGENT_MODE != "deep"):
        parser.error("--missing-quarter requires fixture-only deep mode")
    if AGENT_MODE == "deep":
        # Wrap (do not replace) the installed SDK so this HTTP acceptance proves
        # the production entry point reaches it, exactly once per unique turn.
        from qianzhi_harness import run_verify_refine
        with patch("qianzhi_harness.run_verify_refine", wraps=run_verify_refine) as actual:
            check()
        assert actual.await_count == len(ISSUERS), actual.await_count
        assert all(call.kwargs["max_rounds"] == 3 for call in actual.await_args_list)
        print("Installed SDK exact verify/refine invocations:", actual.await_count)
    else:
        check()
