# Hardened research image (Linux amd64)

This is the release-candidate route for the core research + Harness product. The legacy Debian development image and optional voice/native-provider extensions must not inherit a security acceptance claim. Validate every image separately. No production rollout is implicit.

1. Resolve the official Python 3.12 Alpine 3.24 manifest to its reviewed amd64 content digest. The pinned source in `docker/Dockerfile.alpine-base` is the upstream artifact; a mirror may only supply identical content. Build its updates using the distribution HTTPS repositories and built-in signed APK index verification. Never allow untrusted indexes or packages. Capture package inventory and exact image ID. Rebuild/scan on every release (the signed security repository is intentionally updated, not a permanently frozen vulnerable snapshot).
2. Build the core from the patched base, then the sealed Harness runtime. Network access is disabled during these app builds. The preparation command validates the official locked wheel hashes and every SDK source file against its pinned commit, rejects unlisted archive entries/symlinks/duplicate paths and invalid metadata or RECORD hashes, and pins the SDK build backend. Preserve the exact final wheel hash as part of the release evidence; rebuilt wheels may have different archive timestamps.

```sh
# Run from the repository directory; use a separate empty directory for the base build context.
mkdir -p /tmp/bp-base-context
mkdir -p /tmp/bp-alpine-wheels
docker build --pull=false -f docker/Dockerfile.alpine-base -t bp-alpine-base:local /tmp/bp-base-context
python docker/prepare-harness-wheelhouse.py --platform musllinux_1_1_x86_64 --sdk-repo /path/to/qianzhi-harness --output /tmp/bp-alpine-wheels --download
docker build --network=none --pull=false -f docker/Dockerfile --build-arg BP_CORE_BASE_IMAGE=bp-alpine-base:local -t bp-alpine-core:local .
docker build --network=none --pull=false -f docker/Dockerfile.harness --build-arg BP_RUNTIME_IMAGE=bp-alpine-core:local -t bp-alpine-runtime:local /tmp/bp-alpine-wheels
```

3. After obtaining and verifying the current vulnerability database and scanner, run a strict vulnerability scan on the exact image ID. Do not suppress severities, unfixed items, or individual vulnerabilities. An empty report is not a pass. The gate rejects missing package coverage, unexpected runtime dependencies, mismatched image identity, stale reports/databases, retained build layers and any detected vulnerability. It does not detect all unknown vulnerabilities. Keep the raw scan, database timestamp, hash, SBOM, source revision and image attestation in release evidence.

```sh
id=$(docker image inspect bp-alpine-runtime:local --format '{{.Id}}')
: > /tmp/bp-empty-ignore
trivy --cache-dir /path/to/verified-trivy-cache image --scanners vuln --offline-scan --skip-db-update --skip-java-db-update --image-src docker --list-all-pkgs --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL --ignorefile /tmp/bp-empty-ignore --format json --output /tmp/bp-runtime-vulns.json --exit-code 1 "$id"
python docker/verify-supply-gate.py --report /tmp/bp-runtime-vulns.json --db-metadata /path/to/verified-trivy-cache/db/metadata.json --image-id "$id"
```

4. Execute the isolated Docker functional and persistence tests, real product UI, gateway-only routing, and the data-provider/credential paths actually required in the deployment. Do not reuse real credentials in a test or automatically retry model calls. Deploy only the accepted exact image, with UID/GID 10001, read-only root, all capabilities dropped, no-new-privileges, explicit mounted state/logs, loopback or private network, and reviewed data-plane allowlists. Preserve existing data and verify rollback before a deliberate rollout.

**Voice / additional runtime packages:** optional glibc native wheels are not validated against musl. Build those independently, explicitly using the `build_tools` stage where needed, then remove installation tooling and re-scan/re-accept the resulting image. Do not label optional variants as passed on the basis of this core image.
