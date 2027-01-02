"""Fail-closed acceptance of an exact, zero-known-vulnerability Alpine Harness image.
Run Trivy separately with no ignore rules, all severities, --list-all-pkgs and exit 1.
This verifies evidence coverage, identity and freshness, not scanner completeness.
"""
import argparse
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re


def utc(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return stamp.astimezone(timezone.utc)


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def gate(report, metadata, expected_id, lock, now=None):
    now = now or datetime.now(timezone.utc)
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", expected_id) is not None, "invalid image ID")
    require(report.get("ArtifactType") == "container_image", "not container image evidence")
    meta = report["Metadata"]
    require(meta["ImageID"] == expected_id, "image ID differs")
    require(meta["OS"]["Family"] == "alpine" and meta["OS"]["Name"].startswith("3.24."), "expected supported Alpine 3.24")
    require(meta["ImageConfig"]["architecture"] == "amd64", "expected amd64")
    require(meta["ImageConfig"]["config"]["User"] == "10001:10001", "runtime user/group mismatch")
    require(1 <= len(meta["DiffIDs"]) <= 2, "expected sealed root filesystem, not prior build layers")
    created = utc(report["CreatedAt"])
    updated = utc(metadata["UpdatedAt"])
    require(timedelta(0) <= created - updated <= timedelta(hours=48), "stale or future database")
    require(timedelta(minutes=-5) <= now - created <= timedelta(hours=24), "stale or future scan report")
    results = report["Results"]
    os_results = [r for r in results if r.get("Type") == "alpine" and r.get("Class") == "os-pkgs"]
    py_results = [r for r in results if r.get("Type") == "python-pkg" and r.get("Class") == "lang-pkgs"]
    require(len(os_results) == len(py_results) == 1, "missing or ambiguous scan coverage")
    os_packages = os_results[0]["Packages"]
    require(len(os_packages) >= 30, "unexpectedly low OS package inventory")
    os_names = {p["Name"] for p in os_packages}
    require({"musl", "sqlite-libs", "libssl3", "libcrypto3", "busybox", "ca-certificates"} <= os_names, "essential OS package coverage missing")
    expected = {}
    for line in lock.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        m = re.fullmatch(r"([\w.-]+)==([^\s]+) --hash=sha256:[a-f0-9]{64}", line.strip())
        require(m is not None, "invalid lock entry")
        name = canonical(m.group(1))
        if name != "pip":
            expected[name] = m.group(2)
    expected["qianzhi-harness"] = "0.4.0.dev9"
    packages = py_results[0]["Packages"]
    actual = {canonical(p["Name"]): p["Version"] for p in packages}
    require(len(packages) == len(actual) and actual == expected, "Python runtime lock inventory differs")
    require(all(not r.get("Vulnerabilities") for r in results), "known vulnerability present")
    return {"image": expected_id, "os_packages": len(os_packages), "python_packages": len(actual), "known_vulnerabilities": 0}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--db-metadata", type=Path, required=True)
    p.add_argument("--image-id", required=True)
    args = p.parse_args()
    try:
        load = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))
        result = gate(load(args.report), load(args.db_metadata), args.image_id,
                      Path(__file__).with_name("harness-requirements-alpine.lock").read_text())
    except (ValueError, KeyError, TypeError, OSError) as exc:
        p.exit(2, f"SUPPLY GATE BLOCKED: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
