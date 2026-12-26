"""Launch actual product HTTP behind the existing offline studio fixture and run Edge UI tests.

Uses an isolated temporary database and mock-only upstream. Never starts Docker or port 8765.
The browser refuses external origins. Evidence screenshots are saved outside the checkout.
"""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
fixture = runpy.run_path(str(root / "scripts" / "verify-research-studio.py"), run_name="studio_ui_fixture")
case = fixture["Cases"]("test_boundary_and_example")
try:
    case.setUp()
    profile = case.profile()
    output = tempfile.mkdtemp(prefix="bp-studio-ui-")
    env = dict(os.environ, BP_STUDIO_QA_PORT=str(case.port), BP_STUDIO_QA_PROFILE=profile, BP_STUDIO_QA_DIR=output)
    with patch("beyondprice.live.LiveSources.studio_reads", return_value=fixture["china"]()) as company_reads, patch(
        "beyondprice.live.LiveSources.check_studio_source"
    ), patch(
        "beyondprice.data.research_sources.ResearchSources.macro",
        return_value={"scope": "latest_available_observations", "warnings": ["Synthetic UI fixture"], "evidence": []},
    ) as macro:
        subprocess.run(["node", str(root / "scripts" / "verify-research-studio-ui.cjs")], cwd=root, env=env, check=True, timeout=180)
        assert company_reads.call_count == 1, company_reads.call_count
        assert macro.call_count == 1, macro.call_count
    assert len(case.calls) == 1, len(case.calls)
    print("Actual product fixture: 1 explicit mocked model dispatch, 1 patched company read, 1 patched macro read, no actual provider.")
    print("Screenshots:", output)
finally:
    case.doCleanups()
