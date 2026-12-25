"""Zero-cost factor budget acceptance. Only loopback sockets are used."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.factor_budget import FactorBudget


def exercise(path):
    ledger = FactorBudget(path)
    hold = "synthetic-tariff"
    assert ledger.reserve("seed", "prior", 760, tariff_ref=hold) == "reserved"
    assert ledger.begin("seed", "prior")
    assert ledger.reconcile("seed", "prior", 760, receipt_ref="mock-receipt") == "settled"

    barrier = Barrier(2)
    before_dispatch = Barrier(2)
    attempted = []

    class Mock(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            attempted.append(self.path)
            self.close_connection = True  # accepted upstream, no receipt

    with ThreadingHTTPServer(("127.0.0.1", 0), Mock) as gateway:
        worker = Thread(target=gateway.serve_forever, daemon=True)
        worker.start()

        def reserve(i):
            case = FactorBudget(path)
            barrier.wait(timeout=5)
            run_id = f"run-{i}"
            call = f"call-{i}"
            status = case.reserve(run_id, call, 30, tariff_ref=hold)
            before_dispatch.wait(timeout=5)
            if status == "reserved":
                assert case.begin(run_id, call)
                conn = HTTPConnection(*gateway.server_address, timeout=5)
                try:
                    conn.request("POST", f"/{call}")
                    conn.getresponse()
                    raise AssertionError("mock must break the response")
                except RemoteDisconnected:
                    pass
                finally:
                    conn.close()
            return i, status

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = dict(pool.map(reserve, (0, 1)))
        finally:
            gateway.shutdown()
            worker.join(timeout=5)
    assert len(attempted) == 1, attempted
    assert list(results.values()).count("reserved") == 1
    assert sorted(results.values()) == ["budget_exhausted", "reserved"]
    return f"run-{next(i for i in results if results[i] == 'reserved')}"


def after_restart(path):
    ledger = FactorBudget(path)
    active = [ledger.snapshot(f"run-{i}") for i in (0, 1)]
    rows = [(entry["run_id"], row) for entry in active for row in entry["calls"]]
    assert len(rows) == 1
    run_id, row = rows[0]
    call = row["call_id"]
    assert row["billing_pending"] and row["held_cents"] == 30 and row["actual_cents"] is None
    assert ledger.snapshot("seed")["calls"][0]["actual_cents"] == 760
    assert ledger.reserve(run_id, call, 30, tariff_ref="synthetic-tariff") == "duplicate"
    assert not ledger.begin(run_id, call)
    assert ledger.reserve("new", "new", 1, tariff_ref="synthetic-tariff") == "billing_unconfirmed"
    assert ledger.mark_uncertain(run_id, call)
    assert FactorBudget(path).snapshot(run_id)["calls"][0]["billing_pending"]
    print("ZERO-PAID PASS: one concurrent call reached loopback, restart kept 790 cents occupied and blocked replay/outbound.")


def exercise_receipts(path):
    ledger = FactorBudget(path)
    assert ledger.reserve("one", "a", 10, tariff_ref="mock") == "reserved"
    assert ledger.reserve("other", "a", 10, tariff_ref="mock") == "conflict"
    assert not ledger.begin("other", "a")
    assert ledger.reconcile("one", "a", 8, receipt_ref="r1") == "not_started"
    assert ledger.begin("one", "a")
    assert ledger.reconcile("one", "a", 8, receipt_ref="r1") == "settled"
    assert ledger.reconcile("one", "a", 8, receipt_ref="r1") == "duplicate"
    assert ledger.reconcile("one", "a", 9, receipt_ref="r1") == "conflict"
    assert ledger.reserve("two", "b", 10, tariff_ref="mock") == "reserved"
    assert ledger.begin("two", "b")
    assert ledger.reconcile("two", "b", 5, receipt_ref="r1") == "conflict"
    assert ledger.reconcile("two", "b", 11, receipt_ref="r2") == "bound_breached"
    assert ledger.reserve("three", "c", 1, tariff_ref="mock") == "billing_unconfirmed"
    try:
        FactorBudget(path, operating_cents=900)
    except ValueError:
        pass
    else:
        raise AssertionError("config changed persisted limits")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("seed", "resume"):
        mode, database = sys.argv[1], Path(sys.argv[2])
        if mode == "seed":
            print("ONE MOCK DISPATCH:", exercise(database))
        else:
            after_restart(database)
    else:
        with TemporaryDirectory() as d:
            exercise(Path(d) / "budget.sqlite3")
            after_restart(Path(d) / "budget.sqlite3")
            exercise_receipts(Path(d) / "receipts.sqlite3")
            print("PASS: duplicate, wrong run, receipt replay and bound breach checks.")
