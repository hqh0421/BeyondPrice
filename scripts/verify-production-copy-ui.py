"""Bilingual local product copy navigation. Isolated loopback HTTP and synthetic fixtures."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]
fixture=runpy.run_path(str(root/"scripts"/"verify-research-studio.py"),run_name="studio_fixture")
out=tempfile.mkdtemp(prefix="bp-production-copy-ui-")
for width,lang in [(1440,"zh-CN"),(390,"en-US"),(390,"zh-CN"),(1440,"en-US")]:
    case=fixture["Cases"]("test_boundary_and_example")
    try:
        case.setUp()
        env=dict(os.environ,BP_COPY_QA_PORT=str(case.port),BP_COPY_QA_DIR=out,BP_COPY_QA_WIDTH=str(width),BP_COPY_QA_LANG=lang)
        subprocess.run(["node",str(root/"scripts"/"verify-production-copy-ui.cjs")],cwd=root,env=env,check=True,timeout=180)
        assert not case.calls,case.calls
    finally:
        case.doCleanups()
print("All page navigation checks complete, zero mock model calls; screenshots:",out)
