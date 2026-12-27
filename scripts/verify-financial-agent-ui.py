"""Windows Edge scenarios against actual isolated product HTTP and synthetic SEC/LLM."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
fixture=runpy.run_path(str(root/"scripts"/"verify-research-studio.py"),run_name="studio_fixture")
sec_fixture=runpy.run_path(str(root/"scripts"/"verify-sec-live-agent.py"),run_name="sec_fixture")
from beyondprice.data.research_sources import ResearchSources

case=fixture["Cases"]("test_boundary_and_example")
upstream=[]
def download(url,agent,maximum,timeout,deadline):
    upstream.append(url)
    return json.dumps(sec_fixture["fixture"](url)).encode()
sources=ResearchSources(user_agent="BeyondPrice fixture@example.invalid",download=download)
try:
    with patch("beyondprice.research_studio.ResearchSources",return_value=sources):
        case.setUp()
    first=case.req({"action":"save","id":None,"provider":"openai_compatible","endpoint":f"http://127.0.0.1:{case.model_port}","model":"fixture-model","label":"Research 40K","credential":"none","api_key":"","context_window":40960,"max_output_tokens":4096},path="/api/v1/models/settings")["last_saved_id"]
    second=case.req({"action":"save","id":None,"provider":"openai_compatible","endpoint":f"http://127.0.0.1:{case.model_port}","model":"fixture-alt","label":"Research 8K","credential":"none","api_key":"","context_window":8192,"max_output_tokens":2048},path="/api/v1/models/settings")["last_saved_id"]
    assert first!=second and len(case.calls)==2 and all(c.get("max_tokens")==32 for c in case.calls), case.calls
    case.calls.clear()  # two synthetic save-and-test probes, distinct from research dispatches
    def plan(prompt):
        if "observations" not in prompt:return ["sec_financials","sec_quarterly","sec_filings"]
        used={o["tool"] for o in prompt["observations"]}
        return [n for n in ("sec_quarterly","sec_financials","sec_filings") if n not in used][:2]
    case.plan_callback=plan
    output=tempfile.mkdtemp(prefix="bp-financial-agent-ui-")
    env=dict(os.environ,BP_STUDIO_QA_PORT=str(case.port),BP_STUDIO_QA_DIR=output,BP_STUDIO_QA_MODEL=first,BP_STUDIO_QA_ALT=second)
    # Hold a manual deep response after real streamed text but before saving.
    # A single read-only status query from the browser releases the producer.
    from threading import Event
    from beyondprice.ai_research import AiResearch
    run, status = AiResearch.run, AiResearch.turn_status
    gates = {}

    def delayed(self, data, *, stream=None, **kwargs):
        if stream is None or data.get("agent_mode") != "deep":
            return run(self, data, stream=stream, **kwargs)
        gate = gates[data["turn_id"]] = Event()

        def forward(packet):
            stream(packet)
            if packet["type"] == "delta" and not gate.wait(12):
                raise AssertionError("preview status was never checked")
        return run(self, data, stream=forward, **kwargs)

    def observed(self, turn_id):
        result = status(self, turn_id)
        if turn_id in gates and result["state"] == "pending":
            gates[turn_id].set()
        return result

    with patch.object(AiResearch, "run", delayed), patch.object(AiResearch, "turn_status", observed):
        subprocess.run(["node",str(root/"scripts"/"verify-financial-agent-ui.cjs")],cwd=root,env=env,check=True,timeout=180)
    assert len(gates) == 3 and all(g.is_set() for g in gates.values())
    assert len(case.calls)==16,len(case.calls)
    assert sum(1 for c in case.calls if "tool_ids" in c["messages"][0]["content"])==8
    assert len(upstream)==3,len(upstream)  # two widths, three modes, one issuer; shared source cache
    print("Two widths, eight real UI/HTTP turns; 16 mock model calls; three synthetic SEC source requests; output:",output)
finally:
    case.doCleanups()
