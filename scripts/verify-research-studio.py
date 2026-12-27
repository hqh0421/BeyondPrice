"""Offline research-studio acceptance; actual loopback HTTP and mock-only model dispatch."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from copy import deepcopy
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.server import create_server
from beyondprice.live import LiveError
from beyondprice.research_studio import _SECTIONS

ROUTE = "/api/v1/research-studio"

def manual():
    return {"symbol":"600519.SH","industry":"consumer","currency":"CNY","history":[
        {"year":2024,"period_end":"2024-12-31","disclosed_date":"2025-04-01","revenue":"100000000",
         "net_income":"10000000","op_profit":"15000000","ocf":"11000000","capex":"5000000"}],
        "assumptions":{},"manual_source":"PRIVATE-LOCAL-SOURCE-NOTE"}

def china():
    def item(fields):
        return {"year":2024,"period_end":"2024-12-31","disclosed_date":"2025-04-15","updated":"2025-04-15",
                "org_type":"通用","fields":fields}
    return 7, {"income":{"items":[item({"TOTAL_OPERATE_INCOME":"100000000","PARENT_NETPROFIT":"10000000",
               "OPERATE_PROFIT":"15000000"})]}}

def sec():
    fact={"start":"2024-01-01","end":"2024-12-31","filed":"2025-03-01",
          "accn":"0000012345-25-000001","fy":2024,"fp":"FY","form":"10-K","val":1000}
    return {"cik":12345,"entityName":"Example","facts":{"us-gaap":{
        "RevenueFromContractWithCustomerExcludingAssessedTax":{"units":{"USD":[fact]}},
        "NetIncomeLoss":{"units":{"USD":[dict(fact,val=100)]}}}}}

class Cases(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        owner=self
        original_connect=socket.socket.connect
        def guarded(s,address):
            if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
                raise AssertionError("external connection prohibited")
            return original_connect(s,address)
        self.guard=patch.object(socket.socket,"connect",guarded)
        self.guard.start();self.addCleanup(self.guard.stop)
        self.env=patch.dict(os.environ,{"BP_DISABLE_WATCH_REFRESH":"1"},clear=False)
        self.env.start();self.addCleanup(self.env.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"research.sqlite3"
        class Model(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.calls.append(req)
                try:
                    msg=json.loads(req["messages"][-1]["content"])
                except json.JSONDecodeError:
                    if req.get("max_tokens")!=32 or req.get("stream"):
                        raise
                    body=json.dumps({"model":req["model"],"choices":[{"index":0,"message":{"role":"assistant","content":"OK"},"finish_reason":"stop"}],"usage":{"prompt_tokens":4,"completion_tokens":1,"total_tokens":5}}).encode()
                    self.send_response(200);self.send_header("Content-Type","application/json")
                    self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body);return
                ev=msg.get("evidence",[])
                citation=f" [{ev[0]['id']}]" if ev else ""
                answer="\n\n".join("# "+heading+"\n\n"+"Synthetic mock report"+citation for heading in _SECTIONS)
                if "tool_ids" in req["messages"][0]["content"] and hasattr(owner, "plan_callback"):
                    answer = json.dumps({"tool_ids": owner.plan_callback(msg)})
                elif "tool_ids" in req["messages"][0]["content"] and hasattr(owner, "planned_tools"):
                    answer = json.dumps({"tool_ids": owner.planned_tools})
                if req.get("stream"):
                    frames = [
                        {"choices":[{"index":0,"delta":{"content":answer},"finish_reason":"stop"}]},
                        {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":30,"total_tokens":130}},
                    ]
                    body = ("".join("data: "+json.dumps(frame)+"\n\n" for frame in frames)+"data: [DONE]\n\n").encode()
                    self.send_response(200);self.send_header("Content-Type","text/event-stream")
                    self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
                    return
                body=json.dumps({"model":"fixture-model","choices":[{"index":0,"message":{"role":"assistant","content":answer},
                                 "finish_reason":"stop"}],"usage":{"prompt_tokens":100,"completion_tokens":30,"total_tokens":130}}).encode()
                self.send_response(200);self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        self.mock=ThreadingHTTPServer(("127.0.0.1",0),Model)
        Thread(target=self.mock.serve_forever,daemon=True).start()
        self.addCleanup(self.mock.server_close);self.addCleanup(self.mock.shutdown)
        self.model_port=self.mock.server_address[1]
        def pin(profile,*args,**kwargs):
            u=urlsplit(profile["endpoint"])
            if u.hostname!="127.0.0.1" or u.port!=self.model_port:
                raise AssertionError("fixture refused non-mock model")
            return u,"127.0.0.1",self.model_port,"127.0.0.1"
        p=patch("beyondprice.model_settings._pinned_target",pin);p.start();self.addCleanup(p.stop)
        self.launch()

    def launch(self):
        self.app,_=create_server(self.db,0,desktop_only=True)
        Thread(target=self.app.serve_forever,daemon=True).start()
        self.port=self.app.server_address[1]
        # Cleanup closure captures each server even after reopen.
        app=self.app
        self.addCleanup(app.server_close);self.addCleanup(app.shutdown)

    def req(self,body,expected=200,*,path=ROUTE,desktop=True,origin=True):
        headers={"Content-Type":"application/json"}
        if desktop:headers["X-BeyondPrice-Desktop"]="1"
        if origin:headers["Origin"]=f"http://127.0.0.1:{self.port}"
        with Connection(self.port) as conn:
            conn.request("POST",path,json.dumps(body,ensure_ascii=False).encode(),headers)
            r=conn.getresponse();data=json.loads(r.read())
            self.assertEqual(r.status,expected,data)
            return data

    def profile(self):
        data=self.req({"action":"save","provider":"openai_compatible","endpoint":f"http://127.0.0.1:{self.model_port}",
                       "model":"fixture-model","credential":"none","api_key":""},path="/api/v1/models/settings")
        return data["last_saved_id"]

    def test_legacy_page_redirect_preserves_request_correlation(self):
        draft = "a" * 32
        queries = [("", "/workbench/"), ("?draft=" + draft, "/workbench/?research_draft=" + draft),
                   ("?draft=invalid", "/workbench/"), ("?draft=" + draft + "&draft=" + draft, "/workbench/"),
                   ("?draft=" + draft + "&draft=", "/workbench/"),
                   ("?" + "&".join("q%d=x" % i for i in range(9)), "/workbench/")]
        for query, location in queries:
            for method in ("GET", "HEAD"):
                with Connection(self.port) as conn:
                    conn.request(method, "/workbench/research-studio.html" + query)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 302)
                    self.assertEqual(response.getheader("Location"), location)
                    self.assertRegex(response.getheader("X-Request-ID"), r"^[a-f0-9]{32}$")
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(response.read(), b"")

    def test_boundary_and_example(self):
        self.req({"action":"example","industry":"consumer"},403,desktop=False)
        self.req({"action":"example","industry":"consumer"},403,origin=False)
        self.req({"action":"example","industry":"consumer","unexpected":"x"},422)
        for industry in ("consumer","manufacturing","bank","software","resources","semiconductor"):
            pack=self.req({"action":"example","industry":industry})
            self.assertTrue(pack["draft"]["synthetic"])
            self.assertEqual(pack["draft"]["symbol"],"DEMO")
            self.assertTrue(all(not e["url"] for e in pack["evidence"]))
            self.assertTrue(pack["result"]["scenarios"][0]["years"])
            self.req({"action":"write","draft_id":pack["draft_id"],"profile_id":uuid4().hex,"turn_id":uuid4().hex,"consent":True},422)
            edited=deepcopy(pack["draft"]);edited["symbol"]="600519.SH"
            self.req({"action":"evaluate","draft_id":pack["draft_id"],"draft":edited},422)
        self.assertEqual(self.calls,[])

    def test_public_evidence_mutation_and_scope(self):
        with patch("beyondprice.live.LiveSources.studio_reads",return_value=china()) as reads, patch("beyondprice.live.LiveSources.check_studio_source") as gate:
            p=self.req({"action":"company","symbol":"600519.SH","industry":"consumer"})
            self.assertEqual(reads.call_count,1)
            gate.assert_called_once_with(7)
            self.assertEqual(p["source_kind"],"public_cn")
            self.assertTrue(any(e["source"]=="Eastmoney F10" for e in p["evidence"]))
            self.assertTrue(all(e["id"].startswith("E") for e in p["evidence"]))
            self.assertEqual(p["result"]["history"][0]["revenue"],"100000000")
            price_draft=deepcopy(p["draft"]);price_draft["price"]="5";price_draft["price_date"]="2025-04-16"
            mixed=self.req({"action":"evaluate","draft_id":p["draft_id"],"draft":price_draft})
            self.assertEqual(mixed["source_kind"],"mixed")
            d=deepcopy(p["draft"]);d["history"][0]["revenue"]="120000000";d["history"][0]["evidence_ids"]=["E999"]
            updated=self.req({"action":"evaluate","draft_id":p["draft_id"],"draft":d})
            self.assertEqual(updated["source_kind"],"manual")
            self.assertFalse(any(e["source"]=="Eastmoney F10" for e in updated["evidence"]))
            self.assertNotIn("E999",updated["result"]["history"][0]["evidence_ids"])
            old=self.req({"action":"get","draft_id":p["draft_id"]})
            self.assertEqual(old["result"]["history"][0]["revenue"],"100000000")
            self.assertNotEqual(p["draft_id"],updated["draft_id"])
            self.assertEqual(reads.call_count,1)
            gate.side_effect=LiveError("LIVE_SETTINGS_CHANGED")
            self.req({"action":"write","draft_id":p["draft_id"],"profile_id":uuid4().hex,"turn_id":uuid4().hex,"consent":True},409)
        self.assertEqual(self.calls,[])
        with patch("beyondprice.live.LiveSources.studio_reads",side_effect=LiveError("PUBLIC_ASHARE_NOT_ENABLED")):
            self.req({"action":"company","symbol":"600519.SH","industry":"consumer"},409)

    def test_ashare_statement_fixture_and_cooldown(self):
        from datetime import datetime,timezone
        from urllib.parse import parse_qs,urlsplit
        from beyondprice.data.ashare_research import ASharePublicResearch,PublicResearchError
        seen=[]
        row={"SECUCODE":"600519.SH","CURRENCY":"CNY","REPORT_DATE":"2024-12-31",
             "REPORT_TYPE":"年报","NOTICE_DATE":"2025-03-15","UPDATE_DATE":"2025-03-15",
             "ORG_TYPE":"通用","TOTAL_OPERATE_INCOME":"1000","PARENT_NETPROFIT":"100"}
        data=[row,dict(row,SECUCODE="600000.SH"),dict(row,REPORT_DATE="2023-06-30"),
              dict(row,REPORT_DATE="2023-12-31",NOTICE_DATE="2099-01-01"),
              dict(row,REPORT_DATE="2022-12-31"),dict(row,REPORT_DATE="2022-12-31",PARENT_NETPROFIT="200")]
        def transport(host,path,headers):
            seen.append((host,path))
            query=parse_qs(urlsplit(path).query)
            self.assertEqual(host,"datacenter-web.eastmoney.com")
            self.assertEqual(query["reportName"],["RPT_F10_FINANCE_GINCOME"])
            self.assertIn("600519.SH",query["filter"][0])
            return json.dumps({"success":True,"result":{"data":data}},ensure_ascii=False).encode()
        reader=ASharePublicResearch(transport=transport,clock=lambda:datetime(2025,4,1,tzinfo=timezone.utc))
        result=reader.studio_statement("600519.SH","income")
        self.assertEqual([x["year"] for x in result["items"]],[2024])
        self.assertEqual(result["items"][0]["fields"]["TOTAL_OPERATE_INCOME"],"1000")
        self.assertNotIn("debt",result["items"][0]["fields"])
        calls=[]
        def limited(*args):
            calls.append(args);raise PublicResearchError("PUBLIC_ASHARE_RATE_LIMIT")
        reader=ASharePublicResearch(transport=limited)
        for kind in ("income","balance"):
            with self.assertRaises(PublicResearchError) as err:
                reader.studio_statement("600519.SH",kind)
            self.assertEqual(err.exception.code,"PUBLIC_ASHARE_RATE_LIMIT")
        self.assertEqual(len(calls),1)

    def test_sec_prompt_keeps_all_fact_ids_and_compacts_filing_metadata(self):
        from beyondprice.ai_research import _sec_prompt_evidence
        source = dict(kind="sec_quarterly_fact", source="SEC", url="https://www.sec.gov/Archives/example.htm",
                      unit="USD", period_end="2025-06-30", period_start="2025-01-01", as_of="2025-07-29",
                      period_basis="fiscal_ytd", fiscal_year=2025, fiscal_period="Q2")
        rows = [dict(source, id=f"E{i+1}", field=field, value=str(i)) for i, field in enumerate(("ocf", "capex"))]
        rows.append(dict(rows[-1], id="E3", period_basis="standalone_quarter", period_start="2025-04-01"))
        compact, periods = _sec_prompt_evidence(rows)
        self.assertEqual([row["id"] for row in compact], ["E1","E2","E3"])
        self.assertEqual(compact[0]["period_context"], compact[1]["period_context"])
        self.assertNotEqual(compact[0]["period_context"], compact[2]["period_context"])
        self.assertEqual(periods[compact[0]["period_context"]]["url"], rows[0]["url"])
        self.assertEqual(periods[compact[2]["period_context"]]["period_start"], "2025-04-01")
        self.assertEqual(periods[compact[0]["period_context"]]["period_basis"], "fiscal_ytd")
        self.assertLess(len(json.dumps([compact, periods])), len(json.dumps(rows)))

    def test_sec_import_and_macro_explicit(self):
        p=self.req({"action":"sec_import","symbol":"EXAMPLE","industry":"software","companyfacts":sec()})
        self.assertEqual(p["source_kind"],"sec_import")
        self.assertEqual(p["result"]["history"][0]["revenue"],"1000")
        self.assertTrue(any(e.get("origin")=="user_import_unverified" for e in p["evidence"]))
        self.assertTrue(all(e["source"]!="SEC" for e in p["evidence"] if e.get("kind")=="filed_fact"))
        with patch("beyondprice.data.research_sources.ResearchSources.macro",return_value={"scope":"latest_available_observations","warnings":["fixture"],"evidence":[]}) as macro:
            out=self.req({"action":"macro"})
            self.assertEqual(out["warnings"],["fixture"]);macro.assert_called_once()
        self.assertEqual(self.calls,[])

    def test_public_context_persists_and_requires_model_consent(self):
        from beyondprice.research_studio import _today
        draft = {**manual(), "as_of": _today()}
        p = self.req({"action": "evaluate", "draft": draft})
        item = dict(label="分部收入", value="42", unit="合成单位", period="FY2024",
                    published_on="2025-04-01", url="https://www.sec.gov/Archives/test/")
        request = dict(action="company_observations", draft_id=p["draft_id"], symbol="600519.SH",
                       observations=[item])
        self.req({**request, "symbol": "NVDA"}, 422)
        self.req({**request, "observations": [{**item, "published_on": "2099-01-01"}]}, 422)
        self.req({**request, "observations": [{**item, "url": "http://127.0.0.1/"}]}, 422)
        linked = self.req(request)
        self.assertNotEqual(linked["draft_id"], p["draft_id"])
        macro = dict(kind="observation", label="宏观甲", value="123", unit="合成单位", source="fixture",
                     as_of="2024-12", url="https://www.bls.gov/")
        with patch("beyondprice.data.research_sources.ResearchSources.macro",
                   return_value=dict(evidence=[macro, {**macro, "kind": "release_index", "label": "Excluded"}], warnings=[])):
            updated = self.req({"action": "macro", "draft_id": linked["draft_id"]})
        self.assertTrue(updated["attached"])
        pack = updated["pack"]
        self.assertEqual(pack["context_attached"], 2)
        self.assertEqual(pack["evidence"], self.req({"action": "get", "draft_id": pack["draft_id"]})["evidence"])
        recalc = self.req({"action": "evaluate", "draft_id": pack["draft_id"], "draft": deepcopy(pack["draft"])})
        self.assertEqual(recalc["context_attached"], 2)
        stale = deepcopy(pack["draft"])
        stale["as_of"] = "2025-04-02"
        stale_pack = self.req({"action": "evaluate", "draft_id": pack["draft_id"], "draft": stale})
        self.assertNotIn("context_attached", stale_pack)
        self.req({"action": "macro", "draft_id": stale_pack["draft_id"]}, 422)
        profile = self.profile()
        write = dict(action="write", draft_id=pack["draft_id"], turn_id=uuid4().hex, profile_id=profile)
        self.req({**write, "consent": False}, 403)
        self.assertEqual(self.calls, [])
        self.req({**write, "consent": True})
        prompt = json.loads(self.calls[-1]["messages"][-1]["content"])
        sent = {entry["kind"]: entry for entry in prompt["evidence"]}
        self.assertEqual(sent["issuer_observation"]["value"], "42")
        self.assertEqual(sent["public_macro"]["value"], "123")
        self.assertNotIn("Excluded", json.dumps(prompt))

    def test_manual_review_persistence_and_model_replay(self):
        p=self.req({"action":"evaluate","draft":manual()})
        self.assertEqual(p["source_kind"],"manual")
        self.assertEqual(p["result"]["valuation"]["absolute"]["base"]["status"],"blocked")
        self.assertEqual(self.req({"action":"review","draft_id":p["draft_id"],"text":"Wrong [E999]"})["review"]["status"],"blocked")
        self.assertEqual(self.req({"action":"review","draft_id":p["draft_id"],"text":"Unlinked amount 123"})["review"]["uncited_numeric_lines"],[1])
        profile=self.profile()
        turn=uuid4().hex
        write={"action":"write","draft_id":p["draft_id"],"profile_id":profile,"turn_id":turn,"consent":True}
        self.req({**write,"consent":False},403)
        self.assertEqual(self.calls,[])
        item=self.req(write)
        self.assertEqual(item["ai"]["id"],turn)
        self.assertEqual(item["ai"]["quality_meta"]["studio_id"],p["draft_id"])
        self.assertEqual(len(self.calls),1)
        outbound=json.dumps(self.calls[0],ensure_ascii=False)
        self.assertNotIn("PRIVATE-LOCAL-SOURCE-NOTE",outbound)
        self.assertNotIn("api_key",outbound)
        again=self.req(write)
        self.assertEqual(again["ai"]["id"],turn)
        self.assertEqual(len(self.calls),1)
        revised=manual();revised["history"][0]["revenue"]="110000000"
        p2=self.req({"action":"evaluate","draft":revised,"draft_id":p["draft_id"]})
        self.req({**write,"draft_id":p2["draft_id"]},409)
        self.assertEqual(len(self.calls),1)
        history=self.req({"action":"history"})
        self.assertTrue(any(i["draft_id"]==p["draft_id"] for i in history["items"]))
        reopened=self.req({"action":"get","draft_id":p["draft_id"]})
        self.assertEqual(reopened["ai"]["id"],turn)
        # Reopen actual server and same DB; no model resend.
        self.app.shutdown();self.app.server_close();self.launch()
        restored=self.req({"action":"get","draft_id":p["draft_id"]})
        self.assertEqual(restored["ai"]["id"],turn)
        replay=self.req(write);self.assertEqual(replay["ai"]["id"],turn)
        self.assertEqual(len(self.calls),1)

    def test_original_chat_stream_writes_from_selected_sources(self):
        draft = self.req({"action":"evaluate","draft":manual()})
        profile = self.profile()
        turn = uuid4().hex
        request = dict(symbol="GENERAL",symbols=[],mode="report",question="现金流与利润来源？",
                       profile_id=profile,turn_id=turn,research_draft_id=draft["draft_id"],research_consent=False)
        def send(body):
            with Connection(self.port) as conn:
                conn.request("POST","/api/v1/ai-research/stream",json.dumps(body).encode(),
                             {"Content-Type":"application/json","Origin":f"http://127.0.0.1:{self.port}"})
                response=conn.getresponse()
                self.assertEqual(response.status,200)
                return [json.loads(line) for line in response]
        self.assertEqual(send(request)[-1]["code"],"AI_RESEARCH_DRAFT_UNAVAILABLE")
        self.assertEqual(self.calls,[])
        events=send({**request,"research_consent":True})
        self.assertTrue(any(e["type"]=="delta" for e in events),events)
        saved=events[-1]["item"]
        self.assertEqual(saved["question"],request["question"])
        self.assertEqual(saved["quality_meta"]["studio_subject"],"600519.SH")
        self.assertEqual(saved["quality_meta"]["studio_review"]["status"],"reviewable")
        self.assertTrue(self.calls[0]["stream"])
        self.assertEqual(send({**request,"research_consent":True})[-1]["item"]["id"],turn)
        self.assertEqual(len(self.calls),1)

    def test_report_agent_calls_question_tools_and_replays_without_dispatch(self):
        self.planned_tools = ["a_events"]
        profile = self.profile()
        calls = []
        def query(action, symbol):
            calls.append((action, symbol))
            return {"synthetic": False, "source": "Eastmoney", "instrument_id": symbol, "market": "CN_A",
                    "kind": "dividend", "items": [{"report_date": "2025-12-31", "cash_per_10_shares_cny":"1.25"}]} if action == "a_dividend" else {}
        self.assertEqual(self.req({"question":"宁德时代分红和经营现金流怎么变化","hint":None,"report_tools":True},
                                  path="/api/v1/ai-research/intent")["symbol"],"300750.SZ")
        request = {"symbol":"300750.SZ","symbols":["300750.SZ"],"mode":"report","report_tools":True,
                   "question":"比较宁德时代分红和现金流", "turn_id":uuid4().hex, "profile_id":profile}
        with patch("beyondprice.live.LiveSources.status",return_value={"hithink_market":False,"public_ashare_standby":True}), \
                patch("beyondprice.live.LiveSources.query",side_effect=query):
            result=self.req(request,path="/api/v1/ai-research")
            again=self.req(request,path="/api/v1/ai-research")
        self.assertEqual(calls[0],("a_dividend","300750.SZ"))
        self.assertIn(("a_cash","300750.SZ"),calls)
        self.assertIn(("a_events","300750.SZ"),calls)
        self.assertLessEqual(len(calls),5)
        self.assertEqual(len(calls),len(set(calls)))
        self.assertEqual(len(self.calls),2)
        self.assertEqual(result["item"]["id"],again["item"]["id"])
        self.assertIn("planner:model",result["item"]["tool_trace"])
        prompt = json.loads(self.calls[-1]["messages"][-1]["content"])
        self.assertTrue(any(e["kind"] == "dividend_history" for e in prompt["evidence"]))
        self.assertIn("a_dividend:300750.SZ:ok",prompt["tool_trace"])

    def test_us_reference_and_macro_tool_agent(self):
        self.planned_tools = ["issuer_reference", "public_macro"]
        profile = self.profile()
        draft = {**manual(),"symbol":"NVDA","currency":"USD","industry":"semiconductor"}
        p=self.req({"action":"evaluate","draft":draft})
        fact={"label":"公开数据模拟","value":"42","unit":"USD","period":"FY2024","published_on":"2025-04-01",
              "url":"https://www.sec.gov/Archives/test/"}
        p=self.req({"action":"company_observations","symbol":"NVDA","draft_id":p["draft_id"],"observations":[fact]})
        question="英伟达现金流和美国利率有何关系"
        self.assertEqual(self.req({"question":question,"hint":None,"report_tools":True},path="/api/v1/ai-research/intent")["symbol"],"NVDA")
        self.assertEqual(self.req({"question":"英伟达和宁德时代比较","hint":None,"report_tools":True},path="/api/v1/ai-research/intent")["status"],"ambiguous")
        request={"symbol":"GENERAL","symbols":[],"mode":"report","report_tools":True,
                 "question":question, "turn_id":uuid4().hex,"profile_id":profile}
        macro=dict(kind="observation",label="利率模拟",value="3.5",unit="p",source="fixture",
                   as_of="2026-11-01",url="https://www.bls.gov/")
        with patch.dict(os.environ,{"BP_RESEARCH_PUBLIC_REFERENCE_IDS":p["draft_id"]}), \
             patch("beyondprice.data.research_sources.ResearchSources.macro",return_value={"evidence":[macro],"warnings":[]}):
            reply=self.req(request,path="/api/v1/ai-research")["item"]
        self.assertEqual(reply["quality_meta"]["studio_subject"],"NVDA")
        self.assertEqual({e["kind"] for e in reply["evidence"]},{"issuer_observation","public_macro"})
        self.assertIn("public_macro:NVDA:ok",reply["tool_trace"])
        self.assertEqual(len(self.calls),2)
        self.assertNotIn("PRIVATE-LOCAL-SOURCE-NOTE",json.dumps(self.calls[-1]))

    def test_collision_with_nonstudio_turn_never_visible(self):
        p=self.req({"action":"evaluate","draft":manual()})
        profile=self.profile();turn=uuid4().hex
        ordinary={"symbol":"EDUCATION","question":"Synthetic question","profile_id":profile,"turn_id":turn}
        self.req(ordinary,path="/api/v1/ai-research")
        self.req({"action":"write","draft_id":p["draft_id"],"profile_id":profile,"turn_id":turn,"consent":True},409)
        out=self.req({"action":"get","draft_id":p["draft_id"]})
        self.assertNotIn("ai",out)
        self.assertEqual(len(self.calls),1)

class Connection(HTTPConnection):
    def __init__(self,port): super().__init__("127.0.0.1",port,timeout=20)
    def __enter__(self): return self
    def __exit__(self,*args): self.close()

if __name__=="__main__":unittest.main(verbosity=2)
