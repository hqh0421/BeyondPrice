"""Offline HTTP/SSE checks of context selection and output budget; no external model traffic."""
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch
from uuid import uuid4

_fixture=runpy.run_path(str(Path(__file__).with_name("verify-model-dns.py")))
Base=_fixture["Fixture"]
ms=_fixture["ms"]
HOST=_fixture["HOST"]
PUBLIC=_fixture["PUBLIC"]
SETTINGS=_fixture["SETTINGS"]
STREAM=_fixture["STREAM"]

class ContextCase(Base):
    def request_turn(self, profile, *, context=None, revision=None, turn_id=None, mode="brief", question="What is inflation?", stream=True, **extra):
        body=dict(symbol="EDUCATION",profile_id=profile,question=question,turn_id=turn_id or uuid4().hex,mode=mode,**extra)
        if context is not None:body["context_limit"]=context
        if revision is not None:body["model_revision"]=revision
        return self.request(STREAM if stream else "/api/v1/ai-research",body,raw=stream)
    def result(self,events):
        return next(e["item"] for e in events if e.get("type")=="result")
    def test_mode_sets_output_budget_and_uses_model_maximum(self):
        p=self.save(public_dns=True,context_window=40960,max_output_tokens=4096)["profile"]
        fast=self.result(self.request_turn(p["id"],revision=p["model_revision"],agent_mode="fast"))
        self.assertEqual(fast["generation_limits"]["context_window"],40960)
        self.assertEqual(self.calls[-1]["max_tokens"],1536)
        self.assertIn("Answer the specific question directly",self.calls[-1]["messages"][0]["content"])
        standard=self.result(self.request_turn(p["id"],revision=p["model_revision"],agent_mode="standard"))
        self.assertEqual(standard["generation_limits"]["context_window"],40960)
        self.assertEqual(self.calls[-1]["max_tokens"],4096)
        self.assertIn("structured evidence-led analysis",self.calls[-1]["messages"][0]["content"])
        self.assertNotIn("reasoning_effort",self.calls[-1])

    def test_context_unknown_default_and_legacy_http(self):
        p=self.save(public_dns=True)["profile"]
        self.assertIsNone(p["context_window"]);self.assertIsNone(p["max_output_tokens"])
        self.assertEqual(self.calls[-1]["max_tokens"],32)
        item=self.result(self.request_turn(p["id"],revision=p["model_revision"]))
        self.assertEqual(self.calls[-1]["max_tokens"],4096)
        self.assertEqual(item["generation_limits"],dict(context_window=None,requested_output_tokens=4096,provider_output_tokens=3,finish_reason="stop"))
        legacy=self.request("/api/v1/ai-research",dict(symbol="EDUCATION",profile_id=p["id"],question="Old HTTP caller"))
        self.assertEqual(legacy["item"]["generation_limits"]["requested_output_tokens"],4096)
        self.assertEqual(len(self.calls),3)
        profile={"provider":"ollama","model":"fixture","context_window":65536,"max_output_tokens":4096}
        req=json.loads(ms._research_payload(profile,[{"role":"user","content":"question"}],output_mode="report"))
        self.assertEqual(req["options"],{"num_predict":4096})
        profile={"provider":"openai_compatible","model":"fixture"}
        req=json.loads(ms._research_payload(profile,[{"role":"user","content":"question"}],output_mode="report",stream=True))
        self.assertEqual(req["max_tokens"],8192)
        self.assertEqual(json.loads(ms._research_payload(profile,[{"role":"user","content":"question"}]))["max_tokens"],768)
    def test_caps_and_revision_persist_no_probe_on_cap_edit(self):
        p=self.save(public_dns=True,context_window=8192,max_output_tokens=1000)["profile"]
        pid=p["id"];revision=p["model_revision"]
        self.assertEqual(ms.ModelSettings(self.db).status()["profile"]["context_window"],8192)
        self.assertEqual(len(self.calls),1)
        item=self.result(self.request_turn(pid,context=2048,revision=revision))
        request=self.calls[-1]
        self.assertLessEqual(ms.conservative_input_budget(request["messages"])+request["max_tokens"],2048)
        self.assertLessEqual(request["max_tokens"],1000)
        self.assertEqual(item["generation_limits"]["context_window"],2048)
        count=len(self.calls);self.code(self.request_turn(pid,context=16384,revision=revision),"AI_RESEARCH_MODEL_CONTEXT_INVALID")
        self.assertEqual(len(self.calls),count)
        self.code(self.request_turn(pid,context=1024,revision=revision,question="中"*500),"AI_RESEARCH_MODEL_CONTEXT_INPUT_LIMIT")
        self.assertEqual(len(self.calls),count)
        updated=self.save(pid,public_dns=True,context_window=16384,max_output_tokens=2000)["profile"]
        self.assertNotEqual(updated["model_revision"],revision);self.assertEqual(len(self.calls),count)
        self.code(self.request_turn(pid,context=8192,revision=revision),"AI_RESEARCH_MODEL_PROFILE_CHANGED")
        self.assertEqual(len(self.calls),count)
        self.result(self.request_turn(pid,revision=updated["model_revision"]))
        self.assertEqual(self.calls[-1]["max_tokens"],2000)
        changed=self.request(SETTINGS,dict(action="save",id=pid,label="Changed",provider="openai_compatible",endpoint=f"https://{HOST}/v1",model="other",credential="none",api_key="",public_dns=True))["profile"]
        self.assertIsNone(changed["context_window"]);self.assertIsNone(changed["max_output_tokens"])
        for caps in ({"context_window":1023},{"context_window":128000,"max_output_tokens":128000},{"max_output_tokens":True}):
            self.request(SETTINGS,dict(action="save",id=pid,label="Changed",provider="openai_compatible",endpoint=f"https://{HOST}/v1",model="other",credential="none",api_key="",public_dns=True,**caps),status=422)
    def test_length_and_provider_context_error_no_replay(self):
        p=self.save(public_dns=True)["profile"];pid=p["id"];rev=p["model_revision"]
        self.variant="length";turn=uuid4().hex
        item=self.result(self.request_turn(pid,revision=rev,turn_id=turn))
        self.assertTrue(item["incomplete"]);self.assertEqual(item["generation_limits"]["finish_reason"],"length")
        self.assertEqual(item["generation_limits"]["requested_output_tokens"],4096)
        self.assertEqual(item["generation_limits"]["provider_output_tokens"],3)
        count=len(self.calls)
        self.result(self.request_turn(pid,revision=rev,turn_id=turn));self.assertEqual(len(self.calls),count)
        self.variant="context";self.code(self.request_turn(pid,revision=rev),"AI_RESEARCH_MODEL_CONTEXT_EXCEEDED")
        self.assertEqual(len(self.calls),count+1)
        self.variant="long";item=self.result(self.request_turn(pid,revision=rev))
        self.assertEqual(len(item["answer"]),7000)
        self.assertEqual(len(self.calls),count+2)
    def test_history_excerpts_fit_and_scope_replay_conflict(self):
        p=self.save(public_dns=True,context_window=8192,max_output_tokens=4096)["profile"]
        pid=p["id"];rev=p["model_revision"]
        self.variant="long";head=self.result(self.request_turn(pid,revision=rev))
        self.variant="success";tid=uuid4().hex
        row=self.result(self.request_turn(pid,context=2048,revision=rev,turn_id=tid,parent_id=head["id"]))
        req=self.calls[-1];payload=json.loads(req["messages"][-1]["content"])
        self.assertFalse(payload.get("previous_turns"))
        self.assertLessEqual(ms.conservative_input_budget(req["messages"])+req["max_tokens"],2048)
        count=len(self.calls)
        self.result(self.request_turn(pid,context=2048,revision=rev,turn_id=tid,parent_id=head["id"]))
        self.code(self.request_turn(pid,context=4096,revision=rev,turn_id=tid,parent_id=head["id"]),"AI_RESEARCH_TURN_CONFLICT")
        self.assertEqual(len(self.calls),count)
        recovered=self.request("/api/v1/ai-research/turn?turn_id="+head["id"])
        self.assertEqual(len(recovered["item"]["answer"]),7000)

    def test_explicit_context_requires_model_revision(self):
        p=self.save(public_dns=True,context_window=8192,max_output_tokens=1000)["profile"];pid=p["id"]
        count=len(self.calls)
        for selected in (2048,8192,None):
            body=dict(symbol="EDUCATION",profile_id=pid,question="Explicit scope",turn_id=uuid4().hex,context_limit=selected)
            self.code(self.request(STREAM,body,raw=True),"AI_RESEARCH_INVALID")
            self.request("/api/v1/ai-research",body,status=422)
        self.assertEqual(len(self.calls),count)
        old=self.request("/api/v1/ai-research",dict(symbol="EDUCATION",profile_id=pid,question="Legacy scope"))
        self.assertIn("item",old);self.assertEqual(len(self.calls),count+1)
        body=dict(symbol="EDUCATION",profile_id=pid,question="Explicit Auto",turn_id=uuid4().hex,context_limit=None,model_revision=p["model_revision"])
        self.result(self.request(STREAM,body,raw=True));self.result(self.request(STREAM,body,raw=True))
        self.assertEqual(len(self.calls),count+2)
        self.code(self.request(STREAM,{k:v for k,v in body.items() if k!="context_limit"},raw=True),"AI_RESEARCH_TURN_CONFLICT")
        self.assertEqual(len(self.calls),count+2)

    def test_ollama_actual_terminal_reason_unknown_or_reported(self):
        self.dns=[PUBLIC]
        p=self.request(SETTINGS,dict(action="save",id=None,label="Synthetic Ollama",provider="ollama",endpoint=f"https://{HOST}",model="fixture",credential="none",api_key=""))["profile"]
        count=len(self.calls)
        for variant,reason in (("unknown_reason",None),("null_reason",None),("success","stop"),("length","length")):
            self.variant=variant
            for stream in (False,True):
                result=self.request_turn(p["id"],revision=p["model_revision"],stream=stream)
                item=self.result(result) if stream else result["item"]
                self.assertEqual(item["generation_limits"]["finish_reason"],reason)
                self.assertEqual(item.get("incomplete",False),reason=="length")
                self.assertEqual(item["answer"],"Synthetic answer")
        self.assertEqual(len(self.calls),count+8)

    def test_actual_report_mode_output_and_old_context_unchanged(self):
        p=self.save(public_dns=True,context_window=65536,max_output_tokens=10000)["profile"]
        evidence=[{"id":"E1","kind":"quote","symbol":"600000.SH","value":"synthetic"}]
        self.variant="report"
        with patch("beyondprice.ai_research._collect_report_evidence",return_value=(evidence,["synthetic"],None)):
            body=dict(symbol="600000.SH",symbols=["600000.SH"],profile_id=p["id"],question="Report",mode="report",turn_id=uuid4().hex,context_limit=65536,model_revision=p["model_revision"])
            result=self.result(self.request(STREAM,body,raw=True))
        self.assertEqual(result["generation_limits"]["requested_output_tokens"],8192)
        self.assertEqual(self.calls[-1]["max_tokens"],8192)
        self.assertEqual(result["report_mode"],"report")

if __name__=="__main__":
    suite=unittest.TestSuite(ContextCase(n) for n in ("test_mode_sets_output_budget_and_uses_model_maximum","test_context_unknown_default_and_legacy_http","test_caps_and_revision_persist_no_probe_on_cap_edit","test_length_and_provider_context_error_no_replay","test_actual_report_mode_output_and_old_context_unchanged","test_history_excerpts_fit_and_scope_replay_conflict","test_explicit_context_requires_model_revision","test_ollama_actual_terminal_reason_unknown_or_reported"))
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
