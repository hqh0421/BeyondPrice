"""Exercise the published port and a disposable SQLite volume on the local Docker engine."""
import argparse
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def exercise(port, recreate, read_operational, require_harness=False):
    def request(path, *, body=None, headers=None, status=200, redirect=None):
        con = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            payload = json.dumps(body).encode() if body is not None else None
            con.request("POST" if payload is not None else "GET", path, payload, headers or {})
            response = con.getresponse()
            raw = response.read()
            if redirect is not None:
                require(response.getheader("Location") == redirect, "incorrect legacy studio redirect")
            require(response.status == status, f"{path}: expected {status}, got {response.status}")
            trace_id = response.getheader("X-Request-ID", "")
            require(bool(re.fullmatch(r"[a-f0-9]{32}", trace_id)), "missing local request correlation")
            if path.startswith("/api/"):
                obj = json.loads(raw)
                if status >= 300:
                    require(obj.get("request_id") == trace_id, "error/header request IDs differ")
                return obj
            return raw
        finally:
            con.close()

    caps = request("/api/v1/ai-research/capabilities")
    require(caps.get("fast") is True and caps.get("standard") is True and type(caps.get("deep")) is bool,
            "invalid research mode capabilities")
    require(caps.get("max_planning_rounds") == 3 and caps.get("max_tools") == 5,
            "unexpected deep research budget")
    if require_harness:
        require(caps["deep"], "actual Qianzhi Harness missing from requested image")
    require(request("/api/v1/ready") == {"status": "ready", "synthetic": False}, "wrong desktop readiness")
    workbench = ROOT / "frontend" / "workbench"
    shell = (workbench / "index.html").read_bytes()
    for alias in ("/", "/workbench/", "/research", "/index.html"):
        require(request(alias) == shell, f"stale or alternate desktop {alias}")
    for file in ("styles.css", "connections.css", "connections.js", "inline-settings.css",
                 "inline-settings.js", "inline-market.css", "inline-market.js", "app.js", "brand/mark-mono.svg",
                 "ai-research.js", "ai-tools.js", "ai-history.js", "turn-rail.js", "turn-rail.css", "model-settings.js", "model-settings.css", "hithink-ledger.js", "display-preferences.js",
                 "factor-pool.js", "derivative-cache.js", "research-document.js", "workspace.js", "ai-tools.css", "notification-settings.js", "market-alert-settings.js", "market-board.js", "market-board.css"):
        require(request("/workbench/" + file) == (workbench / file).read_bytes(), f"stale workspace {file}")
    request("/workbench/research-studio.html", status=302, redirect="/workbench/")
    draft = "a" * 32
    request("/workbench/research-studio.html?draft=" + draft, status=302, redirect="/workbench/?research_draft=" + draft)
    request("/workbench/research-studio.html?draft=invalid", status=302, redirect="/workbench/")
    request("/workbench/research-studio.html?draft=" + draft + "&draft=" + draft, status=302, redirect="/workbench/")
    request("/workbench/research-studio.html?draft=" + draft + "&draft=", status=302, redirect="/workbench/")
    request("/workbench/research-studio.html?" + "&".join("q%d=x" % i for i in range(9)), status=302, redirect="/workbench/")
    for path in ("/workbench/research-studio.js", "/workbench/research-studio.css", "/app.js", "/workbench/preview.js", "/workbench/pro-tools.js", "/workbench/research-local.js",
                 "/workbench/session.js", "/.git/config"):
        request(path, status=404)
    for path in ("/api/v1/instruments", "/api/v1/snapshots/demo", "/api/v1/research-runs",
                 "/api/v1/research-history", "/api/v1/research-workspace", "/api/v1/jobs/demo",
                 "/api/v1/local-data"):
        request(path, status=404)
    request("/api/v1/research-runs", body={"instrument_id": "DEMO"}, status=404)
    request("/api/v1/health", headers={"Host": "other.invalid"}, status=403)
    request("/api/v1/health", headers={"Origin": "https://other.invalid"}, status=403)
    request("/api/v1/health", headers={"Sec-Fetch-Site": "cross-site"}, status=403)
    # These reads verify the packaged research UI and recovery route without generating a paid answer.
    require(request("/api/v1/ai-research/turn", status=422)["code"] == "AI_RESEARCH_INVALID",
            "missing research turn validation")
    unseen_turn = uuid4().hex
    require(request(f"/api/v1/ai-research/turn?turn_id={unseen_turn}", status=404)["code"]
            == "AI_RESEARCH_TURN_NOT_FOUND", "missing read-only paid turn recovery route")
    require(not any(request("/api/v1/live/status").values()), "default image connected a provider")
    # New read-only quote cache and separate test gate are part of the shipped image.
    request("/api/v1/watch-quotes", status=403)
    local_headers = {"X-BP-Local": "1"}
    watch = request("/api/v1/watch-quotes", headers=local_headers)
    require(watch["retention"] == "session" and not watch["paused"]
            and not any(row["quote"] for row in watch["rows"]), "default watch cache unexpectedly contains data")
    im = request("/api/v1/notifications", headers=local_headers)
    require(im["test_allowed"] is False and im["delivery_allowed"] is False, "default image enabled IM outbound")
    require(request("/api/v1/factors")["items"], "missing offline factor pool")
    require(request("/api/v1/models/settings")["profiles"] == [], "default image configured a model")
    detail_probe = {"id": "0" * 32, "version": "0" * 32,
                    "section": "positions", "product": "SPOT", "after": ""}
    request("/api/v1/live/detail-cache", body=detail_probe,
            headers={"Content-Type": "application/json"}, status=403)
    headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}
    request("/api/v1/live/settings", body={"action": "set_public_ashare", "enabled": True},
            headers=headers, status=422)
    request("/api/v1/factors/mine", body={"profile_id": "legacy"}, headers=headers, status=403)
    request("/api/v1/factors", body={"name": "fixture", "code": "qa_sample", "expression": "close"},
            headers=headers)
    for payload, code in (({"action": "a_quote", "symbol": "600000.SH"}, "HITHINK_NOT_CONFIGURED"),
                          ({"action": "btc_spot"}, "OKX_PUBLIC_NOT_ENABLED"),
                          ({"action": "okx_balance"}, "OKX_READ_NOT_CONFIGURED")):
        result = request("/api/v1/live/query", body=payload, headers=headers, status=503)
        require(result["code"] == code, "unexpected missing-provider result")
    for action in ("a_income", "a_balance", "a_cash", "a_notices"):
        payload = {"action": action, "symbol": "600000.SH"}
        require(request("/api/v1/live/query", body=payload, headers=headers, status=503)["code"]
                == "HITHINK_NOT_CONFIGURED", "company endpoint ignored disconnected provider")
        request("/api/v1/live/query", body={**payload, "period": "quarterly"}, headers=headers, status=422)
    request("/api/v1/live/query", body={"action": "a_baostock_daily", "symbol": "600000.SH"},
            headers=headers, status=404)
    sentinel = "BP_PROBE_PRIVATE_NOT_FOR_LOGS"
    demo = {"action": "set_okx_read", "region": "global", "api_key": sentinel,
            "api_secret": "dummy-secret", "passphrase": "dummy-passphrase", "simulated": True}
    request("/api/v1/live/settings", body=demo, headers=headers, status=422)
    require(not request("/api/v1/live/status")["okx_read_account"], "demo account was accepted")
    request("/api/v1/live/settings", body={"action": "set_hithink", "key": sentinel}, headers=headers, status=422)
    require(not request("/api/v1/live/status")["hithink_market"], "failed save silently fell back to session")
    result = request("/api/v1/live/settings", body={"action": "set_hithink", "storage": "session", "key": sentinel}, headers=headers)
    require(result["origins"]["hithink"] == "session" and sentinel not in json.dumps(result),
            "session key was not masked/configured correctly")
    recreate()
    require(any(f["code"] == "qa_sample" for f in request("/api/v1/factors")["items"]),
            "factor definition lost on recreation")
    require(not request("/api/v1/live/status")["hithink_market"], "session key survived restart")
    fail_id = request("/api/v1/nonexistent?probe=" + sentinel, status=404)["request_id"]
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        entries = read_operational()
        if any(x.get("request_id") == fail_id for x in entries):
            break
        time.sleep(.1)
    failed = next((x for x in entries if x.get("request_id") == fail_id), None)
    require(failed and failed["route"] == "unmatched" and failed["error_code"] == "NOT_FOUND", "missing error receipt")
    require(all(x.get("schema_version") == 1 and x["timestamp"].endswith("+00:00") for x in entries), "invalid logs")
    require(sentinel not in json.dumps(entries), "secret or query leaked into operational logs")

    # New overview endpoints: verify only disconnected public scopes after recreation.
    # Macro requires explicit visible interest and must not be contacted by this test.
    request("/api/v1/market-cache", status=403)
    market_before = request("/api/v1/market-cache", headers=local_headers)
    require(market_before["retention"] == "session" and len(market_before["entries"]) == 6
            and not any(entry["data"] for entry in market_before["entries"].values()), "unexpected market cache")
    require(market_before["entries"]["index"]["state"] == market_before["entries"]["btc"]["state"] == "disabled",
            "default market sources enabled")
    interest_headers = {**headers, **local_headers}
    request("/api/v1/market-cache-interest", body={"section": "overview", "index": "invalid"},
            headers=interest_headers, status=422)
    for _ in range(3):
        require(request("/api/v1/market-cache-interest", body={"section": "overview", "index": "000001.SH"},
                        headers=interest_headers) == {"accepted": True, "lease_seconds": 75}, "wrong market lease")
    time.sleep(6)
    require(request("/api/v1/market-cache", headers=local_headers) == market_before,
            "disconnected overview lease unexpectedly changed cached data")
    require(not any(request("/api/v1/live/status").values()), "market lease enabled a provider")
    print("PASS: disconnected market cache and duplicate overview leases; exact market JS/CSS resources", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="Reuse an exact locally built image ID (sha256:...), with a fresh test volume")
    parser.add_argument("--require-harness", action="store_true", help="Require the SDK-enabled research mode")
    cli = parser.parse_args()
    image = cli.image
    if image:
        require(bool(re.fullmatch(r"sha256:[a-f0-9]{64}", image)), "provide an exact local image ID")
    # Do not let an inherited remote engine or builder receive the local build.
    for override in ("DOCKER_HOST", "BUILDX_BUILDER", "BUILDKIT_HOST"):
        require(not os.getenv(override), f"unset {override} and select a local Docker context first")
    context = subprocess.check_output(["docker", "context", "show"], text=True).strip()
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"], text=True
    ).strip()
    require(endpoint.startswith(("unix:///", "npipe:////./pipe/")), "select a local Docker context first")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    project = "bpcheck-" + uuid4().hex[:12]
    print(f"Local Docker verification: {project} on 127.0.0.1:{port}", flush=True)
    env = dict(os.environ, BP_PORT=str(port), BP_OPERATIONAL_LOGS="1", COMPOSE_DISABLE_ENV_FILE="1",
               BP_ENABLE_PUBLIC_ASHARE_STANDBY="0", BP_SEC_USER_AGENT="", BP_RESEARCH_DEEP_PRICE="")

    docker = ["docker", "--context", context]
    extra_files = []

    def compose(*args, capture=False, input_text=None):
        return subprocess.run(
            [*docker, "compose", "-f", "docker/compose.yaml", *extra_files, "-p", project, *args],
            cwd=ROOT, env=env, check=True, text=True, encoding="utf-8", input=input_text, stdout=subprocess.PIPE if capture else None
        ).stdout

    def start(*args):
        compose("up", "-d", "--wait", "--wait-timeout", "60", *args)
        published = compose("port", "workspace", str(port), capture=True).strip()
        require(published == f"127.0.0.1:{port}", "unexpected published address")

    def read_operational():
        query = """from pathlib import Path
import json
import os
import stat
root=Path('/var/log/beyondprice/operational-v1')
files=sorted(root.glob('*/*.jsonl'))
assert os.getuid()==10001
assert not Path('/var/lib/beyondprice/operational-v1').exists()
for file in files:
    assert stat.S_IMODE(file.stat().st_mode)==0o600
    assert file.name.split('.')[0] in {'http','worker'} and len(file.parent.name)==10
print(json.dumps([json.loads(line) for f in files for line in f.read_text().splitlines()]))
"""
        return json.loads(compose("exec", "-T", "workspace", "python", "-B", "-c", query, capture=True))

    with TemporaryDirectory(prefix=project) as temp:
        tag = project + ":verify"
        tagged = False
        try:
            if image:
                actual = subprocess.check_output([*docker, "image", "inspect", image, "--format", "{{.Id}}"], text=True).strip()
                require(actual == image, "exact local image unavailable")
                subprocess.run([*docker, "image", "tag", image, tag], check=True)
                tagged = True
                override = Path(temp) / "image.yaml"
                override.write_text("services:\n  workspace:\n    image: " + tag + "\n", encoding="utf-8")
                extra_files.extend(["-f", str(override)])
            else:
                compose("build", "--builder", "default")
            start("--no-build", "--pull", "never")
            if cli.require_harness:
                script = (ROOT / "scripts" / "verify-sec-live-agent.py").read_text(encoding="utf-8")
                compose("exec", "-T", "workspace", "python", "-B", "-", "--fixture", "--agent-mode", "deep", input_text=script)
            exercise(port, lambda: start("--no-build", "--pull", "never", "--force-recreate"), read_operational, require_harness=cli.require_harness)
        finally:
            # Only the randomly named project, disposable volumes and optional temporary image tag.
            try:
                compose("down", "--volumes", *([] if image else ["--rmi", "local"]))
            finally:
                if tagged:
                    subprocess.run([*docker, "image", "rm", tag], check=True)
    print("PASS: real-only desktop routes, explicit disconnected sources, session-only settings, loopback and sanitized operational logs after recreation")


if __name__ == "__main__":
    main()
