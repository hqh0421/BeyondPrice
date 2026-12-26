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
    case.profile()
    def plan(prompt):
        if "observations" not in prompt:return ["sec_financials","sec_quarterly","sec_filings"]
        used={o["tool"] for o in prompt["observations"]}
        return [n for n in ("sec_quarterly","sec_financials","sec_filings") if n not in used][:2]
    case.plan_callback=plan
    output=tempfile.mkdtemp(prefix="bp-financial-agent-ui-")
    env=dict(os.environ,BP_STUDIO_QA_PORT=str(case.port),BP_STUDIO_QA_DIR=output)
    subprocess.run(["node",str(root/"scripts"/"verify-financial-agent-ui.cjs")],cwd=root,env=env,check=True,timeout=180)
    assert len(case.calls)==16,len(case.calls)
    assert sum(1 for c in case.calls if "tool_ids" in c["messages"][0]["content"])==8
    assert len(upstream)==3,len(upstream)  # two widths, three modes, one issuer; shared source cache
    print("Two widths, eight real UI/HTTP turns; 16 mock model calls; three synthetic SEC source requests; output:",output)
finally:
    case.doCleanups()
