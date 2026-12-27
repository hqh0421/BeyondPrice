"""Isolated actual workbench via temporary DB and synthetic HTTP fixtures; no external providers."""
import os,runpy,subprocess,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
fixture=runpy.run_path(str(root/'scripts'/'verify-research-studio.py'),run_name='studio_fixture')
case=fixture['Cases']('test_boundary_and_example')
try:
    case.setUp()
    out=tempfile.mkdtemp(prefix='bp-ui-polish-')
    print('UI_POLISH_SCREENSHOTS',out,flush=True)
    env=dict(os.environ,BP_POLISH_PORT=str(case.port),BP_POLISH_OUT=out)
    subprocess.run(['node',str(root/'scripts'/'verify-ui-polish.cjs')],cwd=root,env=env,check=True,timeout=180)
    assert not case.calls,case.calls
finally:
    case.doCleanups()