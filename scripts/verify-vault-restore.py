"""Offline HTTP/SQLite credential and workspace recovery regression (synthetic data only)."""
from contextlib import contextmanager, closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.server import create_server


MODELS = "/api/v1/models/settings"
ACCOUNTS = "/api/v1/live/accounts"
WORKSPACE = "/api/v1/workspace"
FAKE_KEY = "SYNTHETIC-ONLY-RESTORE-FIXTURE"
NOTE = [{"text": "synthetic note", "time": "2026-01-01T00:00:00Z"}]
SAVE_MODEL = {
    "action": "save", "provider": "openai_compatible",
    "endpoint": "https://fixture.invalid/v1", "model": "restore-fixture",
    "credential": "vault", "api_key": FAKE_KEY,
}


class HttpVaultRecovery(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.good = self.root / "good-master"
        self.bad = self.root / "wrong-master"
        for path, byte in ((self.good, b"a"), (self.bad, b"b")):
            path.write_bytes(byte * 32)
            path.chmod(0o400)
        # Never inherit configured data-source keys or endpoints.
        self.clean_environment = patch.dict(os.environ, {
            name: value for name, value in os.environ.items() if not name.startswith("BP_")
        }, clear=True)
        self.clean_environment.start()
        self.addCleanup(self.clean_environment.stop)
        self.primary = self.root / "primary"
        with self.server(self.primary, self.good) as api:
            saved = api(MODELS, SAVE_MODEL)
            self.assertEqual(saved["vault_state"], "ready")
            self.assertTrue(saved["key_configured"])
            self.workspace = api(WORKSPACE, {
                "version": 1,
                "changes": {"notes": {"revision": 0, "value": NOTE}},
            })

    @contextmanager
    def server(self, workspace, master):
        env = {"BP_CREDENTIAL_MASTER_FILE": str(master)} if master is not None else {}
        with patch.dict(os.environ, env):
            app, _ = create_server(workspace / "research.sqlite3", 0, desktop_only=True)
            thread = Thread(target=app.serve_forever, daemon=True)
            thread.start()
            port = app.server_address[1]

            def api(path, data=None, status=200):
                with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
                    connection.request("GET" if data is None else "POST", path,
                                       None if data is None else json.dumps(data),
                                       {"Content-Type": "application/json",
                                        "Origin": f"http://127.0.0.1:{port}"})
                    response = connection.getresponse()
                    raw = response.read()
                    self.assertNotIn(FAKE_KEY.encode(), raw)
                    self.assertEqual(response.status, status)
                    return json.loads(raw)

            try:
                yield api
            finally:
                app.shutdown()
                app.server_close()
                thread.join(timeout=5)

    def backup(self, name, *, workspace_only=False):
        target = self.root / name
        target.mkdir()
        names = ["workspace.sqlite3"]
        if not workspace_only:
            names += ["credential-vault.sqlite3", "model-settings.sqlite3"]
        # SQLite online-backup API, not a file copy while a database is open.
        for filename in names:
            with closing(sqlite3.connect(self.primary / filename)) as src:
                with closing(sqlite3.connect(target / filename)) as dst:
                    src.backup(dst)
        return target

    def assert_locked(self, target, master):
        db = target / "credential-vault.sqlite3"
        before = db.read_bytes()
        with self.server(target, master) as api:
            status = api(MODELS)
            self.assertEqual(status["vault_state"], "locked")
            self.assertFalse(status["key_configured"])
            self.assertEqual(api(ACCOUNTS)["vault_state"], "locked")
            api(MODELS, SAVE_MODEL, status=422)
            self.assertEqual(api(WORKSPACE), self.workspace)
        self.assertEqual(db.read_bytes(), before, "Opening a broken backup must not mutate the vault")

    def test_valid_backup_restores_vault_and_workspace(self):
        target = self.backup("correct")
        for path in target.glob("*.sqlite3"):
            self.assertNotIn(FAKE_KEY.encode(), path.read_bytes())
        with self.server(target, self.good) as api:
            self.assertEqual(api(MODELS)["vault_state"], "ready")
            self.assertTrue(api(MODELS)["key_configured"])
            self.assertEqual(api(WORKSPACE), self.workspace)

    def test_wrong_master_locks_without_replacing_backup(self):
        self.assert_locked(self.backup("wrong"), self.bad)

    def test_missing_master_locks_without_replacing_backup(self):
        self.assert_locked(self.backup("missing"), None)

    def test_missing_core_account_table_locks_without_recreating(self):
        target = self.backup("partial")
        with closing(sqlite3.connect(target / "credential-vault.sqlite3")) as db, db:
            db.execute("DROP TABLE vault_okx_accounts")
        self.assert_locked(target, self.good)
        with closing(sqlite3.connect(target / "credential-vault.sqlite3")) as db:
            self.assertIsNone(db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='vault_okx_accounts'"
            ).fetchone())

    def test_wrong_core_account_schema_locks_without_recreating(self):
        target = self.backup("wrong-schema")
        with closing(sqlite3.connect(target / "credential-vault.sqlite3")) as db, db:
            db.execute("DROP TABLE vault_okx_accounts")
            db.execute("CREATE TABLE vault_okx_accounts (id TEXT PRIMARY KEY)")
        self.assert_locked(target, self.good)

    def test_workspace_only_restore_does_not_restore_credentials(self):
        target = self.backup("ordinary-only", workspace_only=True)
        with self.server(target, None) as api:
            self.assertEqual(api(WORKSPACE), self.workspace)
            self.assertFalse(api(MODELS)["key_configured"])
            self.assertEqual(api(MODELS)["vault_state"], "disabled")
            # Credential keys cannot be injected through workspace restore.
            api(WORKSPACE, {"version": 1, "changes": {
                "notes": {"revision": 1, "value": []},
                "layout": {"revision": 0, "value": {"tier": "learn", "api_key": FAKE_KEY}},
            }}, status=422)
            self.assertEqual(api(WORKSPACE), self.workspace)


if __name__ == "__main__":
    unittest.main(verbosity=2)
