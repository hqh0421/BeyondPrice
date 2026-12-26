"""Actual isolated browser verifies the gateway onboarding preset and free catalog."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from threading import Thread
root=Path(__file__).resolve().parents[1]
fixture=runpy.run_path(str(root/"scripts"/"verify-zhishu-gateway.py"),run_name="gateway_fixture")
from beyondprice.server import create_server
case=fixture["GatewayTests"]("test_negotiated_stream_and_higher_cap")
try:
    case.setUp();case.streaming=True
    app,_=create_server(Path(case.tmp.name)/"research.sqlite3",0,desktop_only=True)
    Thread(target=app.serve_forever,daemon=True).start();case.addCleanup(app.server_close);case.addCleanup(app.shutdown)
    env=dict(os.environ,BP_GATEWAY_QA_PORT=str(app.server_address[1]),BP_GATEWAY_QA_DIR=tempfile.mkdtemp(prefix="bp-zhishu-ui-"))
    subprocess.run(["node", str(root/"scripts"/"verify-zhishu-gateway-ui.cjs")],cwd=root,env=env,check=True,timeout=100)
    assert len(case.calls)==2 and all(x[0]=="GET" for x in case.calls),case.calls
    print("Two real Edge onboarding cases; two free catalog requests, zero model POST; screenshots:",env["BP_GATEWAY_QA_DIR"])
finally:case.doCleanups()
