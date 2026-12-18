"""Exercise the published port and a disposable SQLite volume on the local Docker engine."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.parse import urlencode
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def exercise(port, recreate, read_operational):
    def request(path, *, body=None, headers=None, status=200):
        con = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            payload = json.dumps(body).encode() if body is not None else None
            con.request("POST" if payload else "GET", path, payload, headers or {})
            response = con.getresponse()
            raw = response.read()
            require(response.status == status, f"{path}: expected {status}, got {response.status}")
            trace_id = response.getheader("X-Request-ID", "")
            require(bool(re.fullmatch(r"[a-f0-9]{32}", trace_id)), "missing local request correlation")
            if path.startswith("/api/"):
                obj = json.loads(raw)
                if status < 300 and not path.startswith("/api/v1/live/"):
                    require(obj.get("synthetic") is True, f"{path}: missing synthetic marker")
                elif status >= 300:
                    require(obj.get("request_id") == trace_id, "error/header request IDs differ")
                return obj
            return raw
        finally:
            con.close()

    require(request("/api/v1/ready")["status"] == "ready", "not ready")
    for file in ["index.html", "app.js", "api.js", "view.js", "model.js", "styles.css"]:
        require(request("/" + file) == (ROOT / "frontend" / file).read_bytes(), f"stale {file}")
    workbench = ROOT / "frontend" / "workbench"
    require(request("/") == (workbench / "index.html").read_bytes(), "stale desktop workspace")
    require(request("/workbench/") == request("/"), "workspace alias differs")
    for file in ("workbench.js", "sidebar.js", "session.js", "preview.js", "local-data-entry.js", "research-local.js", "pro-tools.js", "inline-settings.js", "inline-settings.css", "inline-market.js", "inline-market.css", "connections.js"):
        require(request("/workbench/" + file) == (workbench / file).read_bytes(), f"stale workspace {file}")
    require(not any(request("/api/v1/live/status").values()), "default image should not connect live")
    request("/api/v1/health", headers={"Host": "other.invalid"}, status=403)
    request("/api/v1/health", headers={"Origin": "https://other.invalid"}, status=403)
    request("/api/v1/health", headers={"Sec-Fetch-Site": "cross-site"}, status=403)
    request("/.git/config", status=404)
    request("/api/v1/research-runs", headers={"Origin": "https://other.invalid"}, status=403)
    request("/api/v1/research-runs?scope=other", status=400)
    require(request("/api/v1/research-runs")["runs"] == [], "history should start empty")
    workspace = "/api/v1/research-workspace"
    require(request(workspace) == {"active": [], "latest": [], "overflow": False, "synthetic": True},
            "recovery should start empty")
    request(workspace + "?scope=other", status=400)
    request(workspace, headers={"Origin": "https://other.invalid"}, status=403)

    def submit(body, key=None):
        headers = {"Content-Type": "application/json", "Idempotency-Key": key or body["instrument_id"],
                   "Origin": f"http://127.0.0.1:{port}"}
        return request("/api/v1/research-runs", body=body, headers=headers, status=202)

    def wait_run(path, expected, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            current = request(path)
            if current["status"] in {"succeeded", "partial", "cancelled", "failed"}:
                require(current["report"]["result"] == expected, "wrong research result")
                return path, current
            time.sleep(0.1)
        raise TimeoutError("research worker did not settle")

    def run(body, expected):
        receipt = submit(body)
        require(receipt["replayed"] is False, "expected a new test research")
        return wait_run("/api/v1/research-runs/" + receipt["run_id"], expected)

    equity = {"instrument_id": "DEMO-CN-EQUITY-A", "as_of": "2026-12-14T01:00:00Z", "question": "现金流是多少"}
    path, report = run(equity, "verified")
    evidence = request(path + "/evidence")
    require(evidence["evidence"], "no frozen evidence")
    run({"instrument_id": "BTC-USDT", "as_of": "2026-12-17T07:00:00Z", "question": "比特币现货价格变化"}, "limited")
    history = request("/api/v1/research-runs")
    summaries = history["runs"]
    fields = {"run_id", "job_id", "status", "instrument_id", "question", "as_of", "created_at"}
    require(len(summaries) == 2 and all(set(row) == fields for row in summaries), "unexpected history projection")
    require([row["instrument_id"] for row in summaries] == ["BTC-USDT", equity["instrument_id"]], "history missing or out of order")
    require(summaries[1]["run_id"] == report["run_id"] and summaries[1]["as_of"] == equity["as_of"], "wrong saved run")
    recreate()
    require(request("/api/v1/research-runs") == history, "history changed after container replacement")
    require(request(path) == report, "report changed after container replacement")
    require(request(path + "/evidence") == evidence, "evidence changed after container replacement")
    repeated = submit(equity)
    require(repeated["replayed"] and repeated["run_id"] == report["run_id"], "lost idempotency")
    require(request(workspace)["latest"] == summaries, "incorrect recent terminal recovery")
    fresh = submit(equity, key="original-before-recreate")
    before = request(workspace)
    require(any(row["run_id"] == fresh["run_id"] and row["job_id"] == fresh["job_id"]
                for row in before["active"] + before["latest"]), "original not discoverable before recreate")
    recreate()
    after = request(workspace)
    require(any(row["run_id"] == fresh["run_id"] and row["job_id"] == fresh["job_id"]
                for row in after["active"] + after["latest"]), "original not discoverable after recreate")
    wait_run("/api/v1/research-runs/" + fresh["run_id"], "verified", timeout=40)
    require(request(workspace)["active"] == [], "workspace kept a completed job active")
    require(len(request("/api/v1/research-runs")["runs"]) == 3, "recovery created another report")

    history_api = "/api/v1/research-history"
    target = history_api + "/" + fresh["run_id"]
    report_path = "/api/v1/research-runs/" + fresh["run_id"]
    original = request(report_path)
    frozen_evidence = request(report_path + "/evidence")
    headers = {"Content-Type": "application/json"}
    title = "验收展示标题 %_"
    changed = request(target, body={"title": title, "version": 0}, headers=headers)["run"]
    require(changed["version"] == 1 and changed["question"] == equity["question"], "rename altered the original question")
    require(request(history_api + "?" + urlencode({"q": "%_"}))["runs"] == [changed], "literal search did not find renamed record")
    request(target, body={"archived": True, "version": 0}, headers=headers, status=409)
    archived = request(target, body={"archived": True, "version": 1}, headers=headers)["run"]
    require(not any(row["run_id"] == fresh["run_id"] for row in request(workspace)["latest"]),
            "archived run stayed in automatic recovery")
    recreate()
    require(request(history_api + "?view=archived")["runs"] == [archived], "archive changed after recreate")
    require(request(report_path) == original and request(report_path + "/evidence") == frozen_evidence, "history changed frozen content")
    restored = request(target, body={"archived": False, "version": 2}, headers=headers)["run"]
    require(restored["title"] == title and not restored["archived"], "restore lost the display title")
    require(request(history_api + "?view=archived")["runs"] == [] and
            request(history_api + "?" + urlencode({"q": "%_"}))["runs"] == [restored], "restored record missing")

    sentinel = "BP_PROBE_PRIVATE_QUERY_NOT_FOR_LOGS"
    fail_id = request("/api/v1/nonexistent/" + sentinel + "?probe=" + sentinel, status=404)["request_id"]
    deadline = time.monotonic()+8
    while time.monotonic()<deadline:
        entries=read_operational()
        if any(x.get("request_id")==fail_id for x in entries):
            break
        time.sleep(0.1)
    failed=next((x for x in entries if x.get("request_id")==fail_id),None)
    require(failed and failed["route"]=="unmatched" and failed["error_code"]=="NOT_FOUND", "unsanitized or missing failed route")
    require(all(x.get("schema_version")==1 and x["timestamp"].endswith("+00:00") for x in entries), "invalid log record schema")
    initial = [x for x in entries if x.get("run_id")==report["run_id"] and x.get("job_id")==report["job_id"]]
    require(any(x["module"]=="http" and x["method"]=="POST" and x["status"]==202 for x in initial),
            "no original HTTP trace after Compose recreation")
    require(any(x["module"]=="worker" and x["event"]=="finished" and x["job_status"]=="succeeded" for x in initial),
            "no correlated worker finish after Compose recreation")
    require(not any(x.get("route") in {"/api/v1/ready","/api/v1/health"} and x.get("status")==200 for x in entries),
            "successful health probes should not consume log quota")
    encoded=json.dumps(entries,ensure_ascii=False)
    require(not any(value in encoded for value in (sentinel,equity["question"],title,"original-before-recreate")),
            "private text leaked to operational logs")


def main():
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
    env = dict(os.environ, BP_PORT=str(port), BP_OPERATIONAL_LOGS="1", COMPOSE_DISABLE_ENV_FILE="1")

    def compose(*args, capture=False):
        return subprocess.run(
            ["docker", "--context", context, "compose", "-f", "compose.yaml", "-p", project, *args],
            cwd=ROOT, env=env, check=True, text=True, stdout=subprocess.PIPE if capture else None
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

    try:
        compose("build", "--builder", "default")
        start("--no-build")
        exercise(port, lambda: start("--no-build", "--force-recreate"), read_operational)
    finally:
        # Only this invocation's randomly named Compose project and test volume.
        compose("down", "--volumes", "--rmi", "local")
    print("PASS: loopback, Web assets, boundaries, both markets, recent history search and archive, original job recovery, evidence, idempotency and sanitized operational logs after recreation")


if __name__ == "__main__":
    main()
