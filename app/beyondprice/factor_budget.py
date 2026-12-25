"""Local, fail-closed model spending gate for the factor-research pilot.

All amounts are integer CNY cents, rounded upward by the price adapter.
This module does not price or send provider requests. A trusted adapter must
supply a verified worst-case charge, then call begin immediately before I/O.
"""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from datetime import datetime, timezone
import re


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


class FactorBudget:
    """One SQLite ledger shared by all calls in the pilot, across run IDs."""

    def __init__(self, path: Path, *, operating_cents: int = 800, maximum_cents: int = 1000):
        self.path = Path(path)
        if (type(operating_cents) is not int or type(maximum_cents) is not int
                or not 0 < operating_cents <= maximum_cents <= 1000):
            raise ValueError("invalid budget")
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS factor_budget_limits (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "operating INTEGER NOT NULL, maximum INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO factor_budget_limits VALUES (1, ?, ?)",
                       (operating_cents, maximum_cents))
            if db.execute("SELECT operating,maximum FROM factor_budget_limits").fetchone() != (operating_cents, maximum_cents):
                raise ValueError("budget configuration differs from persisted pilot")
            db.execute("""CREATE TABLE IF NOT EXISTS factor_model_calls(
                call_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, bound INTEGER NOT NULL CHECK(bound > 0),
                tariff_ref TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','started','uncertain','settled')),
                actual INTEGER CHECK(actual >= 0), receipt_ref TEXT, updated_at TEXT NOT NULL
            )""")

    @contextmanager
    def _transaction(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="microseconds")

    @staticmethod
    def _ids(*values):
        if not all(isinstance(x, str) and _ID.fullmatch(x) for x in values):
            raise ValueError("invalid reference")

    def reserve(self, run_id: str, call_id: str, bound_cents: int, *, tariff_ref: str) -> str:
        """Only 'reserved' admits a new claim; duplicates never authorize I/O."""
        self._ids(run_id, call_id, tariff_ref)
        if type(bound_cents) is not int or not 0 < bound_cents <= 1000:
            raise ValueError("invalid worst-case charge")
        with self._transaction() as db:
            prior = db.execute("SELECT run_id,bound,tariff_ref FROM factor_model_calls WHERE call_id=?", (call_id,)).fetchone()
            if prior:
                return "duplicate" if prior == (run_id, bound_cents, tariff_ref) else "conflict"
            if db.execute("SELECT 1 FROM factor_model_calls WHERE state IN ('started','uncertain') OR actual>bound LIMIT 1").fetchone():
                return "billing_unconfirmed"
            operating, maximum = db.execute("SELECT operating,maximum FROM factor_budget_limits").fetchone()
            spent_or_held = db.execute("SELECT coalesce(sum(coalesce(actual,bound)),0) FROM factor_model_calls").fetchone()[0]
            if spent_or_held + bound_cents > min(operating, maximum):
                return "budget_exhausted"
            db.execute("INSERT INTO factor_model_calls VALUES (?,?,?,?, 'reserved',NULL,NULL,?)",
                       (call_id, run_id, bound_cents, tariff_ref, self._now()))
        return "reserved"

    def begin(self, run_id: str, call_id: str) -> bool:
        """Commit a one-way dispatch marker before I/O; never retry a started call."""
        self._ids(run_id, call_id)
        with self._transaction() as db:
            if db.execute("SELECT 1 FROM factor_model_calls WHERE state IN ('started','uncertain') OR actual>bound LIMIT 1").fetchone():
                return False
            return db.execute("UPDATE factor_model_calls SET state='started',updated_at=? "
                              "WHERE call_id=? AND run_id=? AND state='reserved'",
                              (self._now(), call_id, run_id)).rowcount == 1

    def mark_uncertain(self, run_id: str, call_id: str) -> bool:
        self._ids(run_id, call_id)
        with self._transaction() as db:
            return db.execute("UPDATE factor_model_calls SET state='uncertain',updated_at=? "
                              "WHERE call_id=? AND run_id=? AND state='started'",
                              (self._now(), call_id, run_id)).rowcount == 1

    def reconcile(self, run_id: str, call_id: str, actual_cents: int, *, receipt_ref: str) -> str:
        """Record only an independently verified debit, never a token estimate."""
        self._ids(run_id, call_id, receipt_ref)
        if type(actual_cents) is not int or not 0 <= actual_cents <= 1_000_000_000:
            raise ValueError("invalid actual charge")
        with self._transaction() as db:
            row = db.execute("SELECT bound,state,actual,receipt_ref FROM factor_model_calls "
                             "WHERE call_id=? AND run_id=?", (call_id, run_id)).fetchone()
            if row is None or row[1] == "reserved":
                return "not_started"
            if row[1] == "settled":
                return "duplicate" if row[2:] == (actual_cents, receipt_ref) else "conflict"
            if db.execute("SELECT 1 FROM factor_model_calls WHERE receipt_ref=? LIMIT 1", (receipt_ref,)).fetchone():
                return "conflict"
            db.execute("UPDATE factor_model_calls SET state='settled',actual=?,receipt_ref=?,updated_at=? WHERE call_id=?",
                       (actual_cents, receipt_ref, self._now(), call_id))
            return "bound_breached" if actual_cents > row[0] else "settled"

    def snapshot(self, run_id: str) -> dict:
        self._ids(run_id)
        with self._transaction() as db:
            rows = db.execute("SELECT call_id,state,bound,actual,tariff_ref,receipt_ref,updated_at FROM factor_model_calls "
                              "WHERE run_id=? ORDER BY updated_at,call_id", (run_id,)).fetchall()
            return {"run_id": run_id, "calls": [
                {"call_id": call, "state": state, "held_cents": bound if actual is None else 0,
                 "actual_cents": actual, "billing_pending": state in ("started", "uncertain"),
                 "tariff_ref": tariff, "receipt_ref": receipt, "updated_at": updated}
                for call, state, bound, actual, tariff, receipt, updated in rows
            ]}
