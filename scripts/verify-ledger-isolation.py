"""Offline ledger grant and report isolation, through actual loopback HTTP."""
from contextlib import closing, contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.account_cache import AccountCache
from beyondprice.data.hithink_ledger import LedgerAccounts, LedgerError, _MCP
from beyondprice.data.hithink_ledger_oauth import LedgerOAuth, _BINDING, _TABLE
from beyondprice.server import create_server

READ = "/api/v1/ledger/read"
SNAPSHOT = "/api/v1/ledger/snapshot"
AUTHORIZE = "/api/v1/ledger/authorize"
A, B, A_REFRESH = "synthetic-grant-a", "synthetic-grant-b", "synthetic-grant-a-refreshed"
CLIENT_ID = "synthetic-provider-client-id-reused"
UPSTREAM_ID = "synthetic-reused-ledger-id"


class LedgerIsolation(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "workspace"
        self.master = self.root / "master"
        self.master.write_bytes(b"x" * 32)
        self.master.chmod(0o400)
        env = {k: v for k, v in os.environ.items() if not k.startswith("BP_")}
        env["BP_CREDENTIAL_MASTER_FILE"] = str(self.master)
        environment = patch.dict(os.environ, env, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.wall = 100000
        self.calls = []
        self.grants = []
        self.oauth_instances = []
        self.block_call = None
        self.entered, self.release = Event(), Event()

    def oauth_post(self, path, body):
        if path == "/oauth2/register":
            # A client identifier identifies the application, not the user's grant.
            # The provider may return the same ID on repeat registration.
            return {"client_id": CLIENT_ID}
        self.assertEqual(path, "/oauth2/token")
        if body["grant_type"] == "authorization_code":
            token = {"grant-a": A, "grant-b": B}[body["code"]]
            refresh = "refresh-a" if token == A else "refresh-b"
        else:
            self.assertEqual(body["grant_type"], "refresh_token")
            self.assertEqual(body["refresh_token"], "refresh-a")
            token, refresh = A_REFRESH, "refresh-a"
        self.grants.append(body["grant_type"])
        return {"access_token": token, "refresh_token": refresh,
                "expires_in": 30, "token_type": "Bearer", "scope": "tools.read"}

    def mcp_tool(self, token, name, args):
        self.assertIn(token, (A, B, A_REFRESH))
        principal = "B" if token == B else "A"
        self.calls.append((token, name))
        if self.block_call == (token, name):
            self.entered.set()
            if not self.release.wait(4):
                self.fail("synthetic provider barrier timed out")
        if name == "promptAccountSelection":
            return {"fund_key": [{"id": UPSTREAM_ID, "name": "Fixture-" + principal,
                                  "lastSyncTime": "2026-01-20", "param": "fundKey"}]}
        self.assertEqual(args["fundKey"], UPSTREAM_ID)
        if name == "queryStockPosition":
            return {"totalAsset": "11" if principal == "A" else "22", "totalLiability": "0",
                    "holdings": []}
        if name == "queryPnlSummary":
            return {"synthetic_total": "11" if principal == "A" else "22"}
        self.fail("unexpected provider tool " + name)

    @contextmanager
    def server(self):
        def oauth_factory(workspace, port):
            instance = LedgerOAuth(workspace, port, post=self.oauth_post, wall=lambda: self.wall)
            self.oauth_instances.append(instance)
            return instance

        def rpc(mcp, name, args):
            return self.mcp_tool(mcp.token, name, args)

        # Disable only timer dispatch (not any manual route). Every possible
        # provider call in this fixture is synthetic and explicitly recorded.
        with patch("beyondprice.server.LedgerOAuth", side_effect=oauth_factory), \
                patch.object(_MCP, "tool", rpc), patch.object(AccountCache, "start"):
            app, _ = create_server(self.workspace / "research.sqlite3", 0, desktop_only=True)
            thread = Thread(target=app.serve_forever, daemon=True)
            thread.start()
            port = app.server_address[1]

            def api(path, body=None, status=200):
                headers = {"Content-Type": "application/json", "X-BP-Local": "1",
                           "Origin": f"http://127.0.0.1:{port}"}
                with closing(HTTPConnection("127.0.0.1", port, timeout=6)) as conn:
                    conn.request("GET" if body is None else "POST", path,
                                 None if body is None else json.dumps(body), headers)
                    result = conn.getresponse()
                    raw = result.read()
                    for secret in (A, B, A_REFRESH, UPSTREAM_ID):
                        self.assertNotIn(secret.encode(), raw)
                    self.assertEqual(result.status, status, raw)
                    if status == 303:
                        return result.getheader("Location")
                    return json.loads(raw)

            try:
                yield api
            finally:
                app.shutdown()
                app.server_close()
                thread.join(timeout=5)

    def authorize(self, api, grant):
        url = api(AUTHORIZE, {})["url"]
        state = parse_qs(urlsplit(url).query)["state"][0]
        self.assertEqual(api("/bp-tzzb-callback?" + urlencode({"state": state, "code": grant}),
                             status=303), "/bp-tzzb-complete")

    def report(self, api, binding, status=200):
        return api(READ, {"action": "report", "binding": binding, "section": "profit", "page": 1},
                   status=status)

    def test_direct_report_revalidates_token_and_does_not_reuse_across_credentials(self):
        token = [A]
        outer = self

        class Rpc:
            def __init__(self, value):
                self.value = value

            def tool(self, name, args):
                return outer.mcp_tool(self.value, name, args)

        a = LedgerAccounts(token_file="", token_getter=lambda: token[0], rpc=Rpc)
        b = LedgerAccounts(token_file="", token_getter=lambda: B, rpc=Rpc)
        selection = ("fundKey", UPSTREAM_ID)
        self.assertEqual(a.report(selection, "profit", 1)["entries"], [[["synthetic_total"], "11"]])
        token[0] = None
        with self.assertRaises(LedgerError):
            a.report(selection, "profit", 1)
        self.assertEqual(b.report(selection, "profit", 1)["entries"], [[["synthetic_total"], "22"]])
        self.assertEqual(self.calls, [(A, "queryPnlSummary"), (B, "queryPnlSummary")])

    def test_reauthorization_same_client_id_invalidates_previous_grant(self):
        with self.server() as api:
            self.authorize(api, "grant-a")
            before = api(READ, {"action": "open"})
            self.assertEqual(before["snapshot"]["assets"], "11")
            binding = before["binding"]
            self.assertEqual(self.report(api, binding)["entries"], [[["synthetic_total"], "11"]])
            self.authorize(api, "grant-b")
            # Before querying the newly authorized account, no old grant snapshot
            # or selection binding may survive, even if provider ID is unchanged.
            self.assertIsNone(api(SNAPSHOT)["snapshot"])
            calls = list(self.calls)
            self.assertEqual(self.report(api, binding, status=409)["code"], "LEDGER_SELECTION_EXPIRED")
            self.assertEqual(self.calls, calls)
            after = api(READ, {"action": "open"})
            self.assertEqual(after["snapshot"]["assets"], "22")
            self.assertNotEqual(after["binding"], binding)
            self.assertEqual(self.report(api, after["binding"])["entries"], [[["synthetic_total"], "22"]])

    def test_legacy_grant_keeps_binding_during_refresh_then_new_grant_invalidates(self):
        with self.server() as api:
            # A pre-upgrade encrypted record has no authorization generation.
            self.oauth_instances[-1]._save(CLIENT_ID, {"access_token": A,
                "refresh_token": "refresh-a", "expires_in": 30,
                "token_type": "Bearer", "scope": "tools.read"})
            before = api(READ, {"action": "open"})
            self.assertEqual(before["snapshot"]["assets"], "11")
            self.wall += 31
            self.assertEqual(self.report(api, before["binding"])["entries"],
                             [[["synthetic_total"], "11"]])
            self.assertEqual(api(SNAPSHOT)["binding"], before["binding"])
            self.authorize(api, "grant-b")
            self.assertIsNone(api(SNAPSHOT)["snapshot"])

    def test_invalid_generation_hides_snapshot_and_rejects_report(self):
        with self.server() as api:
            self.authorize(api, "grant-a")
            before = api(READ, {"action": "open"})
            oauth = self.oauth_instances[-1]
            item = oauth._load()
            original = oauth._vault.seal(_BINDING, item)
            # Corrupt just the declared generation but keep an authenticated
            # ciphertext, to exercise record validation rather than decryption.
            item["generation"] = "invalid"
            with closing(oauth._vault.connect()) as db, db:
                db.execute(f"UPDATE {_TABLE} SET sealed=? WHERE id=1",
                           (oauth._vault.seal(_BINDING, item),))
            self.assertIsNone(api(SNAPSHOT)["snapshot"])
            self.assertEqual(self.report(api, before["binding"], status=503)["code"],
                             "LEDGER_AUTH_REQUIRED")
            # Retain the encrypted snapshot on uncertain local credentials;
            # recovering the exact authorized record makes it available again.
            with closing(oauth._vault.connect()) as db, db:
                db.execute(f"UPDATE {_TABLE} SET sealed=? WHERE id=1", (original,))
            self.assertEqual(api(SNAPSHOT)["binding"], before["binding"])

    def test_old_inflight_report_cannot_return_after_reauthorization(self):
        with self.server() as api:
            self.authorize(api, "grant-a")
            before = api(READ, {"action": "open"})
            self.block_call = (A, "queryPnlSummary")
            result, errors = [], []

            def request():
                try:
                    result.append(self.report(api, before["binding"], status=409))
                except BaseException as exc:
                    errors.append(exc)

            thread = Thread(target=request)
            thread.start()
            try:
                self.assertTrue(self.entered.wait(3))
                self.authorize(api, "grant-b")
                self.assertIsNone(api(SNAPSHOT)["snapshot"])
            finally:
                self.release.set()
                thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            if errors:
                raise errors[0]
            self.assertEqual(result[0]["code"], "LEDGER_SELECTION_EXPIRED")

    def test_old_inflight_positions_cannot_write_after_reauthorization(self):
        with self.server() as api:
            self.authorize(api, "grant-a")
            self.block_call = (A, "queryStockPosition")
            result, errors = [], []

            def request():
                try:
                    result.append(api(READ, {"action": "open"}, status=409))
                except BaseException as exc:
                    errors.append(exc)

            thread = Thread(target=request)
            thread.start()
            try:
                self.assertTrue(self.entered.wait(3))
                self.authorize(api, "grant-b")
            finally:
                self.release.set()
                thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            if errors:
                raise errors[0]
            self.assertEqual(result[0]["code"], "LEDGER_SELECTION_EXPIRED")
            self.assertIsNone(api(SNAPSHOT)["snapshot"])
            after = api(READ, {"action": "open"})
            self.assertEqual(after["snapshot"]["assets"], "22")

    def test_restart_retains_current_grant_then_reauthorization_invalidates(self):
        with self.server() as api:
            self.authorize(api, "grant-a")
            before = api(READ, {"action": "open"})
            self.assertEqual(before["snapshot"]["assets"], "11")
        with self.server() as restarted:
            restored = restarted(SNAPSHOT)
            self.assertEqual(restored["binding"], before["binding"])
            self.assertEqual(restored["snapshot"]["assets"], "11")
            self.authorize(restarted, "grant-b")
            self.assertIsNone(restarted(SNAPSHOT)["snapshot"])
            self.assertEqual(self.report(restarted, before["binding"], status=409)["code"],
                             "LEDGER_SELECTION_EXPIRED")

    def test_refresh_retains_current_grant_and_disconnect_erases_snapshot(self):
        with self.server() as api:
            self.authorize(api, "grant-a")
            before = api(READ, {"action": "open"})
            self.assertEqual(before["snapshot"]["assets"], "11")
            self.wall += 31
            self.assertEqual(self.report(api, before["binding"])["entries"],
                             [[["synthetic_total"], "11"]])
            self.assertEqual(self.grants, ["authorization_code", "refresh_token"])
            self.assertEqual(self.calls[-1], (A_REFRESH, "queryPnlSummary"))
            self.assertEqual(api(SNAPSHOT)["binding"], before["binding"])
            api(READ, {"action": "disconnect"})
            self.assertIsNone(api(SNAPSHOT)["snapshot"])
            calls = list(self.calls)
            self.assertTrue(self.report(api, before["binding"])["paused"])
            self.assertEqual(self.calls, calls)
        with self.server() as restarted:
            self.assertIsNone(restarted(SNAPSHOT)["snapshot"])
            self.assertTrue(restarted(SNAPSHOT)["paused"])
            self.assertEqual(self.calls, calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
