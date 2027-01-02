"""Offline synthetic acceptance for native-host local CLI model backends and Harness integration."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from time import monotonic
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from beyondprice import local_cli_models as cli_mod
from beyondprice.agent_research import (
    ResearchBudget,
    build_harness_chat_model,
    harness_available,
    run_deep,
)
from beyondprice.model_settings import ModelSettings, ModelSettingsError


_FAKE_CODEX = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
prompt = sys.stdin.read()
mode = os.environ.get("FAKE_CLI_MODE", "ok")
log_file = os.environ.get("FAKE_CLI_LOG")
if log_file:
    with open(log_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({{
            "bin": "codex", "args": args, "cwd": os.getcwd(),
            "bp_vars": sorted(k for k in os.environ if k.upper().startswith("BP_")),
            "cwd_entries": os.listdir("."), "prompt_len": len(prompt),
        }}) + "\\n")

if mode == "auth_failed":
    sys.stderr.write("Error: authentication required, not logged in\\n")
    sys.exit(1)
if mode == "model_not_found":
    sys.stderr.write("Error: model_not_found\\n")
    sys.exit(1)
if mode == "rate_limited":
    sys.stderr.write("HTTP 429 rate limit exceeded\\n")
    sys.exit(1)
if mode == "empty":
    print(json.dumps({{"type": "turn.completed"}}))
    sys.exit(0)
if mode == "sleep":
    import time
    time.sleep(5)
    sys.exit(0)

out_idx = args.index("-o") + 1 if "-o" in args else None
if "Select evidence tools" in prompt:
    if '"sec_financials"' in prompt and '"observations":[]' in prompt:
        reply = json.dumps({{"tool_ids": ["sec_financials", "sec_quarterly"]}})
    else:
        reply = json.dumps({{"tool_ids": ["sec_filings"]}})
elif "Reply only: OK." in prompt:
    reply = "OK"
else:
    reply = "Synthetic codex answer [E1]."

if out_idx is not None:
    Path(args[out_idx]).write_text(reply, encoding="utf-8")

if mode == "file_only":
    print(json.dumps({{"type": "turn.completed"}}))
    sys.exit(0)

if mode == "stream":
    half = max(1, len(reply) // 2)
    print(json.dumps({{"type": "item.delta", "delta": reply[:half]}}), flush=True)
    print(json.dumps({{"type": "item.delta", "delta": reply[half:]}}), flush=True)
    print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 21, "output_tokens": 9, "total_tokens": 30}}}}), flush=True)
    sys.exit(0)

print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": reply}}}}))
if mode != "no_usage":
    print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 18, "output_tokens": 7, "total_tokens": 25}}}}))
else:
    print(json.dumps({{"type": "turn.completed"}}))
"""

_FAKE_AGY = f"""#!{sys.executable}
import json, os, sys

args = sys.argv[1:]
line = sys.stdin.readline()
env_obj = json.loads(line) if line.strip() else {{}}
prompt = ((env_obj.get("message") or {{}}).get("content") or "")
mode = os.environ.get("FAKE_CLI_MODE", "ok")
log_file = os.environ.get("FAKE_CLI_LOG")
if log_file:
    with open(log_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({{
            "bin": "agy", "args": args, "cwd": os.getcwd(),
            "bp_vars": sorted(k for k in os.environ if k.upper().startswith("BP_")),
            "event": env_obj.get("event"), "prompt_len": len(prompt),
        }}) + "\\n")

if mode == "auth_failed":
    print(json.dumps({{"event": "result", "status": "ERROR", "error": "login required"}}))
    sys.exit(1)
if mode == "model_not_found":
    print(json.dumps({{"event": "result", "status": "ERROR", "error": "unknown model"}}))
    sys.exit(1)
if mode == "sleep":
    import time
    time.sleep(5)
    sys.exit(0)

if "Select evidence tools" in prompt:
    reply = json.dumps({{"tool_ids": ["sec_financials"]}})
elif "Reply only: OK." in prompt:
    reply = "OK"
else:
    reply = "Synthetic agy answer [E1]."

print(json.dumps({{"event": "init"}}), flush=True)
half = max(1, len(reply) // 2)
print(json.dumps({{"event": "step_update", "step": {{"agent_response": {{"text_delta": reply[:half]}}}}}}), flush=True)
print(json.dumps({{"event": "step_update", "step": {{"agent_response": {{"text_delta": reply[half:]}}}}}}), flush=True)
print(json.dumps({{"event": "result", "status": "OK", "response": reply, "usage": {{"input_tokens": 30, "output_tokens": 11, "total_tokens": 41}}}}), flush=True)
"""

_FAKE_CODEBUDDY = f"""#!{sys.executable}
import json, os, sys

args = sys.argv[1:]
prompt = sys.stdin.read()
mode = os.environ.get("FAKE_CLI_MODE", "ok")
log_file = os.environ.get("FAKE_CLI_LOG")
if log_file:
    with open(log_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({{
            "bin": "codebuddy", "args": args, "cwd": os.getcwd(),
            "bp_vars": sorted(k for k in os.environ if k.upper().startswith("BP_")),
            "disable_autoupdater": os.environ.get("DISABLE_AUTOUPDATER"),
            "prompt_len": len(prompt),
        }}) + "\\n")

if mode == "auth_failed":
    sys.stderr.write("unauthorized: please /login\\n")
    sys.exit(1)
if mode == "sleep":
    import time
    time.sleep(5)
    sys.exit(0)

if "Select evidence tools" in prompt:
    reply = json.dumps({{"tool_ids": ["sec_financials"]}})
elif "Reply only: OK." in prompt:
    reply = "OK"
else:
    reply = "Synthetic codebuddy answer [E1]."

is_stream = "stream-json" in args
if is_stream:
    half = max(1, len(reply) // 2)
    print(json.dumps({{"type": "stream_event", "event": {{"type": "content_block_delta", "delta": {{"type": "text_delta", "text": reply[:half]}}}}}}), flush=True)
    print(json.dumps({{"type": "stream_event", "event": {{"type": "content_block_delta", "delta": {{"type": "text_delta", "text": reply[half:]}}}}}}), flush=True)
    print(json.dumps({{"type": "result", "result": reply, "usage": {{"input_tokens": 15, "output_tokens": 6, "total_tokens": 21}}}}), flush=True)
else:
    print(json.dumps({{"type": "result", "result": reply, "usage": {{"input_tokens": 15, "output_tokens": 6, "total_tokens": 21}}}}), flush=True)
"""


def _write_exe(directory: Path, name: str, script: str) -> Path:
    path = directory / name
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class LocalCliModelTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bp-verify-cli-")
        self.root = Path(self._tmp.name)
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.codex = _write_exe(self.bin_dir, "codex", _FAKE_CODEX)
        self.agy = _write_exe(self.bin_dir, "agy", _FAKE_AGY)
        self.codebuddy = _write_exe(self.bin_dir, "codebuddy", _FAKE_CODEBUDDY)
        self.log = self.root / "cli.jsonl"
        self.workspace = self.root / "workspace.sqlite3"
        self.base_env = {
            "BP_ENABLE_LOCAL_CLI_MODELS": "1",
            "BP_RUNTIME_CONTAINER": "",
            "BP_CODEX_CLI_PATH": str(self.codex),
            "BP_AGY_CLI_PATH": str(self.agy),
            "BP_CODEBUDDY_CLI_PATH": str(self.codebuddy),
            "BP_LOCAL_CLI_ALLOWED_DIRS": str(self.bin_dir),
            "FAKE_CLI_LOG": str(self.log),
            "FAKE_CLI_MODE": "ok",
            "BP_MODEL_API_KEY": "secret-should-never-leak",
            "BP_CREDENTIAL_MASTER_KEY": "master-secret-should-never-leak",
            "BP_OKX_API_KEY": "okx-secret-should-never-leak",
        }

    def tearDown(self):
        self._tmp.cleanup()

    def _logs(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_01_disabled_by_default_and_container_fail_closed(self):
        with patch.dict(os.environ, {**self.base_env, "BP_ENABLE_LOCAL_CLI_MODELS": ""}, clear=False):
            with patch.object(cli_mod, "is_container_runtime", return_value=False):
                models = ModelSettings(self.workspace)
                st = models.status()
                self.assertEqual(st["local_cli"]["enabled"], False)
                self.assertEqual(st["local_cli"]["container"], False)
                # Ensure no host paths leak in status JSON
                self.assertNotIn(str(self.bin_dir), json.dumps(st))
                res = models.configure({
                    "action": "save", "label": "Codex", "provider": "codex_cli",
                    "endpoint": "cli://codex", "model": "default", "credential": "none", "api_key": "",
                })
                self.assertEqual(res["profile"]["check"]["status"], "cli_disabled")
                self.assertEqual(self._logs(), [])

        with patch.dict(os.environ, {**self.base_env, "BP_RUNTIME_CONTAINER": "1"}, clear=False):
            models = ModelSettings(self.workspace)
            st = models.status()
            self.assertEqual(st["local_cli"]["container"], True)
            self.assertEqual(st["local_cli"]["enabled"], False)
            pid = st["default_id"]
            with self.assertRaises(ModelSettingsError) as ctx:
                models.generate_research(pid, [{"role": "user", "content": "hi"}], "call-container-1")
            self.assertEqual(ctx.exception.state, "blocked")
            self.assertEqual(self._logs(), [])

    def test_02_allowlist_and_profile_guards(self):
        with patch.dict(os.environ, self.base_env, clear=False), patch.object(cli_mod, "is_container_runtime", return_value=False):
            models = ModelSettings(self.workspace)
            # Disallowed endpoint / credential / api_key / public_dns
            for bad in (
                {"provider": "codex_cli", "endpoint": "https://api.example.com/v1", "credential": "none", "api_key": ""},
                {"provider": "codex_cli", "endpoint": "cli://agy", "credential": "none", "api_key": ""},
                {"provider": "codex_cli", "endpoint": "cli://codex", "credential": "session", "api_key": "abc"},
                {"provider": "codex_cli", "endpoint": "cli://codex", "credential": "none", "api_key": "", "public_dns": True},
            ):
                with self.assertRaises(ModelSettingsError):
                    models.configure({"action": "save", "model": "default", **bad})

            # Disallowed binary basename
            evil = _write_exe(self.bin_dir, "evil-bin", _FAKE_CODEX)
            with patch.dict(os.environ, {"BP_CODEX_CLI_PATH": str(evil)}, clear=False):
                with self.assertRaises(cli_mod.LocalCliError) as ctx:
                    cli_mod.resolve_cli_binary("codex_cli")
                self.assertEqual(ctx.exception.state, "blocked")

            # Outside allowed directory
            other = self.root / "other"
            other.mkdir()
            outside = _write_exe(other, "codex", _FAKE_CODEX)
            with patch.dict(os.environ, {"BP_CODEX_CLI_PATH": str(outside)}, clear=False):
                with self.assertRaises(cli_mod.LocalCliError) as ctx:
                    cli_mod.resolve_cli_binary("codex_cli")
                self.assertEqual(ctx.exception.state, "blocked")

            # Relative path rejected
            with patch.dict(os.environ, {"BP_CODEX_CLI_PATH": "bin/codex"}, clear=False):
                with self.assertRaises(cli_mod.LocalCliError) as ctx:
                    cli_mod.resolve_cli_binary("codex_cli")
                self.assertEqual(ctx.exception.state, "blocked")

            # Missing binary
            with patch.dict(os.environ, {"BP_CODEX_CLI_PATH": str(self.bin_dir / "codex-missing")}, clear=False):
                with self.assertRaises(cli_mod.LocalCliError) as ctx:
                    cli_mod.resolve_cli_binary("codex_cli")
                self.assertEqual(ctx.exception.state, "blocked")

    def test_03_all_three_clis_probe_generate_stream_isolation_and_usage(self):
        with patch.dict(os.environ, self.base_env, clear=False), patch.object(cli_mod, "is_container_runtime", return_value=False):
            models = ModelSettings(self.workspace)
            st = models.status()
            self.assertTrue(st["local_cli"]["enabled"])
            for p in ("codex_cli", "agy_cli", "codebuddy_cli"):
                self.assertTrue(st["local_cli"]["providers"][p]["available"])
            self.assertNotIn(str(self.bin_dir), json.dumps(st))

            for provider, endpoint, expected_word in (
                ("codex_cli", "cli://codex", "codex"),
                ("agy_cli", "cli://agy", "agy"),
                ("codebuddy_cli", "cli://codebuddy", "codebuddy"),
            ):
                saved = models.configure({
                    "action": "save", "id": None, "label": f"Test {provider}",
                    "provider": provider, "endpoint": endpoint, "model": "test-model-1",
                    "credential": "none", "api_key": "",
                })
                pid = saved["last_saved_id"]
                prof = next(row for row in saved["profiles"] if row["id"] == pid)
                self.assertEqual(prof["check"]["status"], "available")

                # Non-streaming generation
                res = models.generate_research(
                    pid,
                    [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Analyze [E1]."}],
                    f"call-{provider}-nonstream",
                    output_mode="quick",
                )
                self.assertIn(expected_word, res["answer"])
                self.assertEqual(res["transport"], f"local_cli:{provider}")
                self.assertEqual(res["generation_limits"]["finish_reason"], "stop")

                # Streaming generation
                deltas = []
                mode_override = "stream" if provider == "codex_cli" else "ok"
                with patch.dict(os.environ, {"FAKE_CLI_MODE": mode_override}, clear=False):
                    sres = models.generate_research(
                        pid,
                        [{"role": "user", "content": "Stream [E1]."}],
                        f"call-{provider}-stream",
                        on_delta=deltas.append,
                        output_mode="brief",
                    )
                self.assertTrue(len(deltas) >= 1)
                self.assertEqual("".join(deltas).strip(), sres["answer"])

            # Verify child process isolation: zero BP_* env vars, isolated empty temp cwd
            logs = self._logs()
            self.assertTrue(len(logs) >= 9)
            for row in logs:
                self.assertEqual(row["bp_vars"], [], f"BP_* env leaked to {row['bin']}: {row['bp_vars']}")
                self.assertNotEqual(Path(row["cwd"]).resolve(), ROOT.resolve())
                if row["bin"] == "codex":
                    self.assertIn("--sandbox", row["args"])
                    self.assertIn("read-only", row["args"])
                    self.assertIn("--ephemeral", row["args"])
                elif row["bin"] == "agy":
                    self.assertEqual(row["event"], "user")
                    self.assertIn("--mode", row["args"])
                    self.assertIn("default", row["args"])
                elif row["bin"] == "codebuddy":
                    self.assertIn("--permission-mode", row["args"])
                    self.assertIn("plan", row["args"])
                    self.assertEqual(row["disable_autoupdater"], "1")

            # Verify exact provider-reported usage was recorded without fabrication
            usage = models.usage()
            self.assertEqual(usage["source"], "provider_reported")
            self.assertGreaterEqual(usage["totals"]["calls"], 6)
            providers_seen = {row["provider"] for row in usage["models"]}
            self.assertEqual(providers_seen, {"codex_cli", "agy_cli", "codebuddy_cli"})

    def test_04_error_classification_timeout_and_no_usage_fabrication(self):
        with patch.dict(os.environ, self.base_env, clear=False), patch.object(cli_mod, "is_container_runtime", return_value=False):
            models = ModelSettings(self.workspace)
            saved = models.configure({
                "action": "save", "id": None, "label": "Codex Err", "provider": "codex_cli",
                "endpoint": "cli://codex", "model": "default", "credential": "none", "api_key": "",
            })
            pid = saved["last_saved_id"]

            # Missing usage stays None (never fabricated)
            before_calls = models.usage()["totals"]["calls"]
            with patch.dict(os.environ, {"FAKE_CLI_MODE": "no_usage"}, clear=False):
                res = models.generate_research(pid, [{"role": "user", "content": "No usage test"}], "call-no-usage")
                self.assertIsNone(res["generation_limits"]["provider_output_tokens"])
            self.assertEqual(models.usage()["totals"]["calls"], before_calls)

            # -o file fallback when stdout JSON has no message text
            with patch.dict(os.environ, {"FAKE_CLI_MODE": "file_only"}, clear=False):
                res = models.generate_research(pid, [{"role": "user", "content": "File fallback"}], "call-file-only")
                self.assertIn("Synthetic codex answer", res["answer"])

            # Sanitized error states
            for fake_mode, expected_state in (
                ("auth_failed", "auth_failed"),
                ("model_not_found", "model_not_found"),
                ("rate_limited", "rate_limited"),
                ("empty", "empty_response"),
            ):
                with patch.dict(os.environ, {"FAKE_CLI_MODE": fake_mode}, clear=False):
                    with self.assertRaises(ModelSettingsError) as ctx:
                        models.generate_research(pid, [{"role": "user", "content": "err"}], f"call-{fake_mode}")
                    self.assertEqual(ctx.exception.state, expected_state)

            # Timeout kills child cleanly with zero auto-retry
            before_logs = len(self._logs())
            with patch.dict(os.environ, {"FAKE_CLI_MODE": "sleep"}, clear=False):
                with self.assertRaises(cli_mod.LocalCliError) as ctx:
                    cli_mod.generate_cli_once(
                        {"provider": "codex_cli", "model": "default"},
                        [{"role": "user", "content": "slow"}],
                        monotonic() + 0.4,
                    )
                self.assertEqual(ctx.exception.state, "timeout")
            self.assertEqual(len(self._logs()) - before_logs, 1)

    def test_05_qianzhi_harness_deep_research_and_chat_model_adapter(self):
        if not harness_available():
            self.skipTest("qianzhi-harness 0.4.0.dev8 not installed in current Python interpreter")
        from qianzhi_harness import Agent, AgentConfig, HumanMessage, ModelDispatchHooks

        with patch.dict(os.environ, self.base_env, clear=False), patch.object(cli_mod, "is_container_runtime", return_value=False):
            models = ModelSettings(self.workspace)
            saved = models.configure({
                "action": "save", "id": None, "label": "Codex Harness", "provider": "codex_cli",
                "endpoint": "cli://codex", "model": "default", "credential": "none", "api_key": "",
            })
            pid = saved["last_saved_id"]

            # 1) Full run_deep via qianzhi_harness.run_verify_refine using codex_cli for planning
            menu = {
                "sec_financials": "annual",
                "sec_quarterly": "quarterly",
                "sec_filings": "filings",
                "macro_context": "macro",
            }
            budget = ResearchBudget("req-cli-harness-1")
            evidence = []

            def execute(name):
                row = {"id": f"E{len(evidence)+1}", "kind": "filed_fact", "field": name, "value": "100", "unit": "USD", "period_end": "2025-12-31"}
                evidence.append(row)
                return [row], "ok"

            trace = run_deep(
                menu=menu,
                required=["sec_financials", "sec_quarterly", "sec_filings"],
                defaults=["sec_financials", "sec_quarterly", "sec_filings", "macro_context"],
                question="AAPL deep financial report",
                symbol="AAPL",
                models=models,
                profile=pid,
                scope={},
                budget=budget,
                execute=execute,
                evidence=evidence,
            )
            self.assertTrue(budget.verification_ok)
            self.assertEqual(budget.verification_termination, "verified")
            self.assertEqual(budget.stop, "coverage_ready")
            self.assertEqual(budget.rounds, 2)
            self.assertEqual(budget.planner_calls, 2)
            self.assertIn("sdk:qianzhi-harness:0.4.0.dev8", trace)

            # 2) qianzhi_harness.ChatModelBase adapter + ModelDispatchHooks receipt capture
            outcomes = []
            hooks = ModelDispatchHooks(
                authorize=lambda ctx: True,
                terminal=lambda outcome: outcomes.append(outcome),
            )
            agent = Agent(AgentConfig(
                name="bp-local-cli",
                model_factory=lambda: build_harness_chat_model(models, pid, "harness-adapter-1", output_mode="quick"),
            ))
            agent_res = asyncio.run(agent.run("Summarize [E1].", dispatch_hooks=hooks))
            self.assertIn("Synthetic codex answer", agent_res.output)
            self.assertEqual(len(outcomes), 1)
            self.assertEqual(outcomes[0].status, "returned")
            self.assertIsNotNone(outcomes[0].receipts)
            self.assertEqual(outcomes[0].receipts[0].usage, {"output_tokens": 7})

    def test_06_http_models_settings_roundtrip_and_no_path_leak(self):
        from http.client import HTTPConnection
        from threading import Thread
        from beyondprice.server import create_server

        with patch.dict(os.environ, self.base_env, clear=False), patch.object(cli_mod, "is_container_runtime", return_value=False):
            httpd, worker = create_server(self.workspace, 0, desktop_only=True)
            port = httpd.server_address[1]
            thread = Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                def call(method, path, payload=None):
                    conn = HTTPConnection("127.0.0.1", port, timeout=10)
                    try:
                        headers = {
                            "Host": f"127.0.0.1:{port}",
                            "Origin": f"http://127.0.0.1:{port}",
                            "Sec-Fetch-Site": "same-origin",
                        }
                        body = None
                        if payload is not None:
                            headers["Content-Type"] = "application/json"
                            body = json.dumps(payload).encode("utf-8")
                        conn.request(method, path, body=body, headers=headers)
                        resp = conn.getresponse()
                        raw = resp.read().decode("utf-8")
                        return resp.status, json.loads(raw)
                    finally:
                        conn.close()

                code, data = call("GET", "/api/v1/models/settings")
                self.assertEqual(code, 200)
                self.assertTrue(data["local_cli"]["enabled"])
                self.assertNotIn(str(self.bin_dir), json.dumps(data))

                # Save agy_cli via HTTP API
                code, saved = call("POST", "/api/v1/models/settings", {
                    "action": "save", "id": None, "label": "Local AGY",
                    "provider": "agy_cli", "endpoint": "cli://agy", "model": "default",
                    "credential": "none", "api_key": "", "public_dns": False,
                })
                self.assertEqual(code, 200)
                self.assertEqual(saved["profile"]["provider"], "agy_cli")
                self.assertEqual(saved["profile"]["check"]["status"], "available")
                self.assertNotIn(str(self.bin_dir), json.dumps(saved))

                # Reject invalid credential on CLI provider via HTTP API
                code, _ = call("POST", "/api/v1/models/settings", {
                    "action": "save", "id": None, "label": "Bad CLI",
                    "provider": "codebuddy_cli", "endpoint": "cli://codebuddy", "model": "default",
                    "credential": "session", "api_key": "abc", "public_dns": False,
                })
                self.assertEqual(code, 422)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
