"""Local-only account cache. Never include in research or workspace exports."""
import json
import re
from contextlib import closing
from hashlib import sha256
from threading import Event, RLock, Thread
from time import time
from uuid import uuid4

from .data.hithink_ledger import LedgerAccounts, LedgerError
from .live import LiveError
from .data.okx_account import OKXAccountError


DETAIL_DENIED = {"OKX_ACCOUNT_ENVIRONMENT","OKX_ACCOUNT_IP","OKX_ACCOUNT_PASSPHRASE",
                 "OKX_ACCOUNT_KEY","OKX_ACCOUNT_SIGNATURE","OKX_ACCOUNT_DENIED","OKX_ACCOUNT_READ_PERMISSION_REQUIRED"}


class AccountCache:
    def __init__(self, live, ledger, oauth):
        self.live, self.ledger, self.oauth = live, ledger, oauth
        self.vault = live._vault
        self.lock, self.stop = RLock(), Event()
        self.records, self.busy, self.failures = {}, set(), {}
        self.pages, self.limits = {}, {}
        self.detail_interests, self.detail_failures = {}, {}
        self.detail_denied = set()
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
        for mapping in (self.detail_interests, self.detail_failures):
            for key in list(mapping):
                if accounts.get(key[0], {}).get("version") != key[1]:
                    del mapping[key]
        for key in list(self.limits):
            if accounts.get(key[0], {}).get("version") != key[1]:
                del self.limits[key]
        self.detail_denied.intersection_update((a["id"], a["version"]) for a in accounts.values())
        return accounts

    def detail_key(self, body):
        if not isinstance(body, dict):
            raise LiveError("LIVE_INVALID_ACTION")
        if set(body) != {"id","version","section","product","after"} or not all(
                isinstance(v, str) and len(v) <= 40 for v in body.values()):
            raise LiveError("LIVE_INVALID_ACTION")
        section, product, after = body["section"], body["product"], body["after"]
        if product not in {"SPOT","MARGIN","SWAP","FUTURES","OPTION"} or not re.fullmatch(r"[0-9]{0,32}", after):
            raise LiveError("LIVE_INVALID_ACTION")
        if section == "positions":
            if after:
                raise LiveError("LIVE_INVALID_ACTION")
            product = "SPOT" # one shared all-products positions request
        elif section not in {"pending","orders","fills","ordersArchive","fillsArchive"}:
            raise LiveError("LIVE_INVALID_ACTION")
        return body["id"], body["version"], section, product, after

    @staticmethod
    def detail_interval(key):
        if key[4] or key[2].endswith("Archive"):
            return 600
        return 60 if key[2] in {"positions","pending"} else 120

    def detail_view(self, body):
        # Registration + local read only, never waits on upstream.
        key = self.detail_key(body)
        with self.lock, self.live._config_lock:
            if self.accounts().get(key[0], {}).get("version") != key[1]:
                raise LiveError("OKX_READ_NOT_CONFIGURED")
            now = time()
            for k, until in list(self.detail_interests.items()):
                if now >= until:
                    del self.detail_interests[k]
            # New cursor must have been provided by this exact account/product/section.
            if key[4] and key not in self.pages and key not in self.detail_interests and not any(
                    k[:4] == key[:4] and row[1].get("after") == key[4] for k,row in self.pages.items()):
                raise LiveError("LIVE_INVALID_ACTION")
            for k in list(self.detail_failures):
                if k not in self.detail_interests and k not in self.pages and now >= self.detail_failures[k][1]:
                    del self.detail_failures[k]
            if key not in self.detail_interests and len(self.detail_interests) >= 12:
                raise LiveError("LIVE_PROVIDER_LIMITED")
            self.detail_interests[key] = now+45
            previous = self.pages.get(key)
            denied = key[:2] in self.detail_denied
            failed = key in self.detail_failures
            stale = bool(previous and (now >= previous[0] or previous[1].get("stale") or failed))
            return {"account_id":key[0], "account_version":key[1], "section":key[2], "product":key[3],
                    "cursor":key[4], "state":"denied" if denied else "failed" if failed else "stale" if stale
                    else "snapshot" if previous else "waiting",
                    "snapshot":None if denied or not previous else previous[1]}

    def detail_tick(self):
        with self.lock:
            now = time()
            for key, until in list(self.detail_interests.items()):
                if now >= until:
                    del self.detail_interests[key]
            key = next((k for k in self.detail_interests if k[0] not in self.busy
                        and now >= self.limits.get(k[:2],0)
                        and now >= self.detail_failures.get(k,(0,0))[1]
                        and now >= self.pages.get(k,(0,None))[0]), None)
            if key is None or now < self.next_okx:
                return
            self.next_okx = now+6
            # Fair rotation without creating a second worker.
            self.detail_interests[key] = self.detail_interests.pop(key)
        try:
            self._fetch_detail(key)
        except LiveError:
            pass

    def deny_details(self, slot, version):
        self.detail_denied.add((slot,version))
        for k in list(self.pages):
            if k[:2] == (slot,version):
                del self.pages[k]

    def _fetch_detail(self, key):
        slot, version = key[:2]
        with self.lock, self.live._config_lock:
            if self.accounts().get(slot, {}).get("version") != version:
                raise LiveError("OKX_READ_NOT_CONFIGURED")
            previous = self.pages.get(key)
            if previous and time() < previous[0] and key[:2] not in self.detail_denied:
                return previous[1]
            if slot in self.busy or time() < self.limits.get(key[:2], 0):
                raise LiveError("LIVE_PROVIDER_LIMITED")
            self.limits[key[:2]] = time() + 1
            client = self.live.account if slot == "default" else self.live._okx_accounts[slot][2]
            self.busy.add(slot)
        try:
            try:
                result = client.detail(*key[2:])
            except OKXAccountError as exc:
                with self.lock:
                    if self.accounts().get(slot, {}).get("version") != version:
                        raise LiveError("OKX_READ_NOT_CONFIGURED") from None
                    count = self.detail_failures.get(key,(0,0))[0]+1
                    delay = min(900, max(120 if exc.code == "OKX_ACCOUNT_RATE_LIMIT" else 60, 60*2**min(count-1,4)))
                    if len(self.detail_failures) >= 80 and key not in self.detail_failures:
                        self.detail_failures.pop(next(iter(self.detail_failures)))
                    self.detail_failures[key] = count, time()+delay
                    self.limits[key[:2]] = max(self.limits.get(key[:2],0),time()+delay)
                    if exc.code in DETAIL_DENIED:
                        self.deny_details(slot,version)
                    if previous and key[:2] not in self.detail_denied:
                        return {**previous[1], "stale": True}
                raise LiveError("LIVE_PROVIDER_UNAVAILABLE") from None
            with self.lock:
                if self.accounts().get(slot, {}).get("version") != version:
                    raise LiveError("OKX_READ_NOT_CONFIGURED")
                if len(self.pages) >= 80 and key not in self.pages:
                    evicted=next(iter(self.pages))
                    self.pages.pop(evicted)
                self.detail_denied.discard(key[:2])
                self.detail_failures.pop(key,None)
                self.pages[key] = time() + self.detail_interval(key), result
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
            if slot in self.busy or time() < self.next_okx or time() < self.limits.get((slot, expected),0):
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
        except Exception as exc:
            with self.lock:
                if self.accounts().get(slot, {}).get("version") == expected:
                    if isinstance(exc, OKXAccountError) and exc.code in DETAIL_DENIED:
                        self.deny_details(slot,expected)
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
                                and a["id"] not in self.busy and time() >= self.limits.get((a["id"],a["version"]),0)
                                and self.due(a["id"], 300)), None)
        if not ledger:
            if account:
                self.balance(account["id"], account["version"])
            else:
                self.detail_tick()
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
