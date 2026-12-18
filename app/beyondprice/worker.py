"""Durable local research orchestration; no network providers."""
from threading import Event, Thread
from time import perf_counter_ns
from uuid import uuid4

from .data import DataError, get_snapshot
from .data.catalog import validate_snapshot
from .jobs import ConflictError, JobRepository, NotFoundError
from .research import build_report

SCOPE = "local-synthetic"
TERMINAL = frozenset({"succeeded", "partial", "failed", "cancelled"})

class ResearchWorker:
    """One worker. Durable discovery and lease fencing belong to JobRepository."""

    def __init__(self, repo: JobRepository, demo_wait: float = 0.4, *, operational=None):
        self.repo = repo
        self.operational = operational
        self.demo_wait = max(0.0, min(demo_wait, 4.0))
        self.stopping, self.wake = Event(), Event()
        self.owner = "local-" + uuid4().hex
        self.thread = Thread(target=self._loop, name="beyondprice-worker", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.wake.set()
        self.thread.join(3)

    def _loop(self):
        while not self.stopping.is_set():
            try:
                for job_id in self.repo.pending(SCOPE, limit=20):
                    if self.stopping.is_set():
                        break
                    self._execute(job_id)
            except Exception:
                # A malformed or unavailable local DB must not spill internals into the response.
                self._log("iteration_failed", error_code="WORKER_LOOP_ERROR")
                self.stopping.wait(0.25)
            self.wake.wait(0.08)
            self.wake.clear()

    def _log(self, event, **fields):
        if self.operational:
            self.operational.emit("worker", event, **fields)

    def _execute(self, job_id):
        try:
            claim = self.repo.claim(SCOPE, job_id, self.owner, lease_seconds=30)
        except (ConflictError, NotFoundError):
            return
        if not claim:
            return
        token = claim["claim_token"]
        started = perf_counter_ns()
        trace = {"job_id": job_id, "run_id": claim["run_id"], "attempt": claim["attempt"]}
        self._log("reclaimed" if claim["attempt"] > 1 else "claimed", job_status="running", **trace)

        def duration():
            return (perf_counter_ns()-started)//1_000_000

        def commit(status, result=None):
            self.repo.finish(SCOPE, job_id, token, status=status, result=result)
            self._log("finished", job_status=status, duration_ms=duration(),
                      error_code=(result or {}).get("error_code"), **trace)

        def finish(status, result=None):
            try:
                commit(status, result)
            except ConflictError:
                if self.repo.get_job(SCOPE, job_id)["status"] == "cancel_requested":
                    try:
                        commit("cancelled")
                    except ConflictError:
                        pass

        if self.stopping.wait(self.demo_wait):
            self._log("interrupted", job_status="running", duration_ms=duration(), **trace)
            return  # Lease recovery handles an interrupted local process, not a user cancellation.
        state = self.repo.get_job(SCOPE, job_id)["status"]
        if state == "cancel_requested":
            finish("cancelled")
            return
        if state in TERMINAL:
            return
        try:
            spec = claim["payload"]
            sid = spec["snapshot_id"]
            stored = self.repo.snapshot_record(SCOPE, sid, legacy="snapshot_venue" not in spec)
            ctx = validate_snapshot(get_snapshot(sid) if stored is None else stored, sid,
                                    instrument_id=spec["instrument_id"], as_of=spec["as_of"])
            if "snapshot_hash" in spec and ctx["snapshot_hash"] != spec["snapshot_hash"]:
                raise ValueError("snapshot digest differs from run binding")
        except (DataError, NotFoundError, ValueError, KeyError):
            finish("failed", {"report": None, "error_code": "FROZEN_SNAPSHOT_UNAVAILABLE"})
            return
        try:
            report = build_report(ctx, spec["question"])
            report["snapshot_hash"] = ctx["snapshot_hash"]
        except Exception:
            finish("failed", {"report": None, "error_code": "RESEARCH_FAILED"})
            return
        finish("partial" if report.get("result") == "limited" else "succeeded", {"report": report})


