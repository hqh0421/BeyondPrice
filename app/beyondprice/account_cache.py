"""Local-only account cache. Never include in research or workspace exports."""
import json
from contextlib import closing
from hashlib import sha256
from threading import Event, RLock, Thread
from time import time
from uuid import uuid4

from .data.hithink_ledger import LedgerAccounts, LedgerError
from .live import LiveError
from .data.okx_account import OKXAccountError


class AccountCache:
    def __init__(self, live, ledger, oauth):
        self.live, self.ledger, self.oauth = live, ledger, oauth
        self.vault = live._vault
        self.lock, self.stop = RLock(), Event()
        self.records, self.busy, self.failures = {}, set(), {}
        self.pages, self.limits = {}, {}
        self.next_okx = 0
        self.catalog, self.catalog_until = {}, 0
        self.last_report = 0
        if self.vault.state == "ready":
            with closing(self.vault.connect()) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS account_cache (slot TEXT PRIMARY KEY, payload BLOB)")
                for slot, payload in db.execute("SELECT slot,payload FROM account_cache"):
                    try:
                        # Bind each bounded vault chunk to its generation, index and count.
                        gen, parts = json.loads(payload)
                        raw = "".join(self.vault.unseal(("snapshot", slot, gen, i, len(parts)),
                                      bytes.fromhex(part)) for i, part in enumerate(parts))
                        self.records[slot] = json.loads(raw)
                    except (ValueError, TypeError, KeyError, RuntimeError):
                        continue

    def save(self, slot, row=None, persist=True, *, disconnect_table=None):
        if self.vault.state == "ready" and (persist or slot in self.records):
            with closing(self.vault.connect()) as db, db:
                if disconnect_table and db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (disconnect_table,)).fetchone():
                    db.execute("DELETE FROM vault_hithink_ledger WHERE id=1")
                if row is None or not persist:
                    db.execute("DELETE FROM account_cache WHERE slot=?", (slot,))
                else:
                    raw = json.dumps(row, separators=(",", ":"))
                    gen = uuid4().hex
                    chunks = [raw[i:i+3900] for i in range(0, len(raw), 3900)]
                    parts = [self.vault.seal(("snapshot", slot, gen, i, len(chunks)), chunk).hex()
                             for i, chunk in enumerate(chunks)]
                    db.execute("INSERT OR REPLACE INTO account_cache VALUES (?,?)",
                               (slot, json.dumps([gen, parts]).encode()))
        if row is None:
            self.records.pop(slot, None)
        else:
            self.records[slot] = row
        self.failures.pop(slot, None)

    def identity(self):
        item = self.oauth._load() if self.oauth else None
        if item:
            if "generation" in item:
                return "oauth-grant:" + item["generation"]
            # Legacy encrypted records retain their old binding until a new grant.
            return "oauth:" + item["id"]
        if self.ledger.status()["configured"]:
            return "file:" + sha256(self.ledger._key().encode()).hexdigest()
        return None

    def accounts(self):
        return {a["id"]: a for a in self.live.accounts()["accounts"]}

    def reconcile(self):
        accounts = self.accounts()
        for slot, row in list(self.records.items()):
            if slot == "ledger":
                if row.get("paused"):
                    continue
                try:
                    if self.identity() != row["version"]:
                        self.catalog.clear()
                        self.save(slot)
                except LedgerError:
                    self.failures.setdefault(slot, (1, time()+60))
            elif accounts.get(slot, {}).get("version") != row["version"]:
                self.save(slot)
        for key in list(self.pages):
            if accounts.get(key[0], {}).get("version") != key[1]:
                del self.pages[key]
        return accounts

    def detail(self, body):
        if set(body) != {"id","version","section","product","after"} or not all(
                isinstance(v, str) and len(v) <= 40 for v in body.values()):
            raise LiveError("LIVE_INVALID_ACTION")
        slot, version = body["id"], body["version"]
        key = (slot, version, body["section"], body["product"], body["after"])
        with self.lock, self.live._config_lock:
            if self.accounts().get(slot, {}).get("version") != version:
                raise LiveError("OKX_READ_NOT_CONFIGURED")
            previous = self.pages.get(key)
            if previous and time() < previous[0]:
                return previous[1]
            if slot in self.busy or time() < self.limits.get(slot, 0):
                raise LiveError("LIVE_PROVIDER_LIMITED")
            self.limits[slot] = time() + 1
            client = self.live.account if slot == "default" else self.live._okx_accounts[slot][2]
            self.busy.add(slot)
        try:
            try:
                result = client.detail(*key[2:])
            except OKXAccountError:
                if not previous:
                    raise LiveError("LIVE_PROVIDER_UNAVAILABLE") from None
                result = {**previous[1], "stale": True}
            with self.lock:
                if self.accounts().get(slot, {}).get("version") != version:
                    raise LiveError("OKX_READ_NOT_CONFIGURED")
                if len(self.pages) >= 80:
                    self.pages.pop(next(iter(self.pages)))
                self.pages[key] = time() + (120 if key[2].startswith(("orders", "fills")) else 30), result
                return result
        finally:
            with self.lock:
                self.busy.discard(slot)

    def failed(self, slot):
        count = self.failures.get(slot, (0, 0))[0] + 1
        self.failures[slot] = count, time() + min(1800, 60 * 2 ** min(count-1, 5))

    def view(self, slot):
        row = self.records.get(slot, {})
        interval = 900 if slot == "ledger" else 300
        stale = slot in self.failures or bool(row and time() >= row["at"] + interval + 30)
        return {"snapshot": row.get("data"), "stale": stale}

    def overview(self):
        with self.lock:
            accounts = self.reconcile()
            return {**self.live.accounts(), "updates": {k: self.view(k) for k in accounts}}

    def balance(self, slot, expected):
        with self.lock:
            if self.accounts().get(slot, {}).get("version") != expected:
                raise LiveError("OKX_READ_NOT_CONFIGURED")
            if slot in self.busy or time() < self.next_okx:
                raise LiveError("LIVE_PROVIDER_LIMITED")
            self.next_okx = time() + 6
            self.busy.add(slot)
        try:
            data = self.live.query("okx_balance", account_id=slot, expected_version=expected)
            with self.lock:
                account = self.accounts().get(slot)
                if not account or account["version"] != expected or data["account_version"] != expected:
                    raise LiveError("OKX_READ_NOT_CONFIGURED")
                self.save(slot, {"data": data, "version": expected, "at": time()},
                          account.get("storage") == "vault")
                return data
        except Exception:
            with self.lock:
                if self.accounts().get(slot, {}).get("version") == expected:
                    self.failed(slot)
            raise
        finally:
            with self.lock:
                self.busy.discard(slot)

    def ledger_view(self):
        row = self.records.get("ledger", {})
        if row.get("paused"):
            return {"paused": True, "snapshot": None}
        if row:
            # Never disclose a cached ledger whose local grant cannot be verified.
            # Keep the encrypted snapshot on ambiguous failure for later recovery.
            try:
                verified = self.identity() == row.get("version")
            except LedgerError:
                verified = False
            if not verified:
                return {"snapshot": None, "stale": True, "choices": [], "paused": False, "binding": None}
        selected = row.get("selection")
        choices = [{**info, "id": key, "selected": selection == selected}
                   for key, (selection, info) in self.catalog.items()]
        return {**self.view("ledger"), "choices": choices, "paused": False,
                "binding": row.get("binding", row.get("data", {}).get("id"))}

    def ledger_action(self, body):
        action = body["action"]
        with self.lock:
            self.reconcile()
            old = self.records.get("ledger")
            if old and old.get("paused") and action != "resume":
                return {**self.ledger.status(), **self.ledger_view()}
            if "ledger" in self.busy:
                raise LedgerError("LEDGER_LIMITED")
            version = self.identity()
            if not version:
                raise LedgerError("LEDGER_AUTH_REQUIRED")
            renewing = self.oauth and self.oauth.status()["authorization"] == "expired"
            if action == "open" and not renewing and self.catalog_until > time() and self.catalog and old:
                return {**self.ledger.status(), **self.ledger_view()}
            if action == "report":
                if not old or not body.get("binding") or body["binding"] != self.ledger_view()["binding"]:
                    raise LedgerError("LEDGER_SELECTION_EXPIRED")
                if time() < self.last_report + 0.6:
                    raise LedgerError("LEDGER_LIMITED")
                self.last_report = time()
            self.busy.add("ledger")
        try:
            if action == "report":
                result = self.ledger.report(old["selection"], body.get("section"), body.get("page"))
                with self.lock:
                    if self.records.get("ledger") is not old or self.identity() != version:
                        raise LedgerError("LEDGER_SELECTION_EXPIRED")
                    return result
            with self.lock:
                choice = self.catalog.get(body.get("id")) if isinstance(body.get("id"), str) else None
            if action == "switch" and not choice:
                raise LedgerError("LEDGER_SELECTION_EXPIRED")
            target = choice[0] if choice else (old or {}).get("selection")
            source = LedgerAccounts(token_getter=self.ledger._key)
            rows = source.read({"action": "accounts"})["accounts"]
            catalog = {a["id"]: (list(source._ids[a["id"]][1:3]),
                                 {k: a[k] for k in ("name", "kind", "last_sync_at")}) for a in rows}
            if not target and rows:
                target = next(iter(catalog.values()))[0]
            matches = [k for k, (s, _) in catalog.items() if s == target]
            with self.lock:
                if self.records.get("ledger") is not old or self.identity() != version:
                    raise LedgerError("LEDGER_SELECTION_EXPIRED")
                self.catalog, self.catalog_until = catalog, time()+600
                if not rows and not old:
                    return {**self.ledger.status(), **self.ledger_view()}
                if len(matches) != 1:
                    self.failed("ledger")
                    raise LedgerError("LEDGER_SELECTION_EXPIRED")
                if old and target == old.get("selection") and not self.due("ledger", 900):
                    return {**self.ledger.status(), **self.ledger_view()}
            if self.stop.wait(0.65):
                raise LedgerError("LEDGER_UNAVAILABLE")
            with self.lock:
                if self.records.get("ledger") is not old or self.identity() != version:
                    raise LedgerError("LEDGER_SELECTION_EXPIRED")
            data = source.read({"action": "positions", "id": matches[0]})
            with self.lock:
                if self.records.get("ledger") is not old or self.identity() != version:
                    raise LedgerError("LEDGER_SELECTION_EXPIRED")
                self.save("ledger", {"version": version, "selection": target, "binding": uuid4().hex,
                                     "data": data, "at": time()})
                return {**self.ledger.status(), **self.ledger_view()}
        except LedgerError:
            with self.lock:
                if action == "open" and self.records.get("ledger") is old and old:
                    self.failed("ledger")
            raise
        finally:
            with self.lock:
                self.busy.discard("ledger")

    def choose(self, body):
        with self.lock:
            if body == {"action": "disconnect"} and self.oauth:
                if "ledger" in self.busy or self.vault.state != "ready":
                    raise LedgerError("LEDGER_LIMITED")
                self.oauth.disconnect(lambda table: self.save("ledger", {"paused": True}, disconnect_table=table))
                self.catalog.clear()
                return {}
            if body == {"action": "forget"}:
                self.catalog.clear()
                self.save("ledger", {"paused": True})
                return {}
            if self.records.get("ledger", {}).get("paused") or "ledger" in self.busy:
                raise LedgerError("LEDGER_LIMITED")
            self.busy.add("ledger")
            previous = self.records.get("ledger")
        try:
            version = self.identity()
            data, selection = self.ledger.read(body, selection=True)
            with self.lock:
                if not version or self.identity() != version or self.records.get("ledger") is not previous:
                    raise LedgerError("LEDGER_SELECTION_EXPIRED")
                self.save("ledger", {"version": version, "selection": selection, "data": data, "at": time()})
            return data
        finally:
            with self.lock:
                self.busy.discard("ledger")

    def refresh_ledger(self, row):
        # A separate list keeps the user's temporary selector IDs valid.
        source = LedgerAccounts(token_getter=self.ledger._key)
        source.read({"action": "accounts"})
        matches = [key for key, record in source._ids.items() if list(record[1:3]) == row["selection"]]
        if len(matches) != 1 or self.stop.wait(0.7):
            raise LedgerError("LEDGER_SELECTION_EXPIRED")
        with self.lock:
            if self.records.get("ledger") is not row or self.identity() != row["version"]:
                return
        data = source.read({"action": "positions", "id": matches[0]})
        with self.lock:
            if self.records.get("ledger") is row and self.identity() == row["version"]:
                self.save("ledger", {**row, "binding": row.get("binding", row["data"]["id"]), "data": data, "at": time()})

    def due(self, slot, interval):
        if slot in self.failures:
            return time() >= self.failures[slot][1]
        return time() >= self.records.get(slot, {}).get("at", 0) + interval

    def tick(self, ledger):
        with self.lock:
            accounts = self.reconcile()
            if ledger:
                row = self.records.get("ledger")
                if not row or row.get("paused") or "ledger" in self.busy or not self.due("ledger", 900):
                    return
                self.busy.add("ledger")
            else:
                if time() < self.next_okx:
                    return
                account = next((a for a in accounts.values() if a.get("storage") == "vault"
                                and self.due(a["id"], 300)), None)
        if not ledger:
            if account:
                self.balance(account["id"], account["version"])
            return
        try:
            self.refresh_ledger(row)
        except Exception:
            with self.lock:
                if self.records.get("ledger") is row:
                    self.failed("ledger")
        finally:
            with self.lock:
                self.busy.discard("ledger")

    def run(self, ledger):
        while not self.stop.wait(3):
            try:
                self.tick(ledger)
            except Exception:
                # Provider exceptions may contain sensitive details.
                self.stop.wait(6)

    def start(self):
        for ledger in (True, False):
            Thread(target=self.run, args=(ledger,), daemon=True).start()
