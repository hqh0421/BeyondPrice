"""Verify the original AI research page with an isolated fixture and mock-only model."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
fixture = runpy.run_path(str(root / "scripts" / "verify-research-studio.py"), run_name="studio_ui_fixture")
case = fixture["Cases"]("test_boundary_and_example")
try:
    case.setUp()
    profile = case.profile()
    draft = case.req({"action": "evaluate", "draft": fixture["manual"]()})
    output = tempfile.mkdtemp(prefix="bp-report-ui-")
    env = dict(os.environ, BP_STUDIO_QA_PORT=str(case.port), BP_STUDIO_QA_PROFILE=profile,
               BP_STUDIO_QA_DRAFT=draft["draft_id"], BP_STUDIO_QA_DIR=output)
    subprocess.run(["node", str(root / "scripts" / "verify-research-studio-ui.cjs")], cwd=root, env=env, check=True, timeout=180)
    from xml.etree import ElementTree
    from zipfile import ZipFile
    for width, risk in [(1440, "不构成投资建议"), (390, "Not investment advice")]:
        with ZipFile(Path(output) / f"{width}.docx") as doc:
            text = " ".join(ElementTree.fromstring(doc.read("word/document.xml")).itertext())
        assert risk in text and "100000000" in text and "[E5]" in text
        for internal in ("HISTORY_NOT_INDEPENDENTLY_VERIFIED", "history.channel_volume", "fcff_dcf",
                         "PRIVATE-LOCAL", "Expand report and evidence", "在对话中展开报告", "Model & usage", "模型与用量"):
            assert internal not in text, internal
    assert len(case.calls) == 2, len(case.calls)
    assert all(c["stream"] for c in case.calls)
    print("Actual product fixture: two explicit mocked calls; no external provider. Screenshots:", output)
finally:
    case.doCleanups()
