"""Native-app OAuth for the fixed, read-only HiThink ledger MCP."""
from base64 import urlsafe_b64encode
from contextlib import closing
from hashlib import sha256
from hmac import compare_digest
from http.client import HTTPException, HTTPSConnection
import json
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
from time import monotonic, time
from urllib.parse import urlencode

from ..credential_vault import CredentialVault, VaultError
from .hithink_ledger import LedgerError, _HOST, _VISIBLE, _decode

MCP_URL = f"https://{_HOST}/mcp"
CALLBACK_PATH = "/bp-tzzb-callback"
_BINDING = ("hithink-ledger-oauth", MCP_URL, 1)
_TOOL_SCOPE = "tools.read"
_STATE = re.compile(r"[a-zA-Z0-9_-]{43}")
_TTL = 180
_LIMIT = 16384
_TABLE = "vault_hithink_ledger"


def _post(path, body, *, connect=HTTPSConnection):
    if path not in ("/oauth2/register", "/oauth2/token"):
        raise LedgerError("LEDGER_INVALID")
    payload = json.dumps(body, ensure_ascii=True) if path.endswith("register") else urlencode(body)
    headers = {"Accept": "application/json", "Accept-Encoding": "identity",
               "Content-Type": "application/json" if path.endswith("register")
               else "application/x-www-form-urlencoded"}
    try:
        with closing(connect(_HOST, timeout=5)) as conn:
            conn.request("POST", path, payload.encode("ascii"), headers)
            reply = conn.getresponse()
            if reply.status == 429:
                raise LedgerError("LEDGER_LIMITED")
            if reply.status in (400, 401, 403):
                raise LedgerError("LEDGER_AUTH_REQUIRED")
            if reply.status not in (200, 201):
                raise LedgerError("LEDGER_UNAVAILABLE")
            if ((reply.getheader("Content-Type") or "").split(";", 1)[0].strip().lower() != "application/json"
                    or (reply.getheader("Content-Encoding") or "identity").lower() != "identity"):
                raise LedgerError("LEDGER_BAD_RESPONSE")
            raw = reply.read(_LIMIT + 1)
        data = _decode(raw) if len(raw) <= _LIMIT else None
        if not isinstance(data, dict):
            raise LedgerError("LEDGER_BAD_RESPONSE")
        return data
    except LedgerError:
        raise
    except (ValueError, UnicodeError, OverflowError, RecursionError):
        raise LedgerError("LEDGER_BAD_RESPONSE") from None
    except (OSError, HTTPException):
        raise LedgerError("LEDGER_UNAVAILABLE") from None


def _clean(value):
    return isinstance(value, str) and _VISIBLE.fullmatch(value) is not None


def _field(query, name):
    values = query.get(name, [])
    return values[0] if type(values) is list and len(values) == 1 and isinstance(values[0], str) else None


class LedgerOAuth:
    """Single local profile; all credential writes are encrypted and atomic."""

    def __init__(self, workspace: Path, port: int, *, vault=None, post=_post, clock=monotonic, wall=time):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid OAuth port")
        self._vault = vault if vault is not None else CredentialVault(workspace)
        self._redirect = f"http://127.0.0.1:{port}{CALLBACK_PATH}"
        self._post, self._clock, self._wall = post, clock, wall
        self._state_lock, self._operation = Lock(), Lock()
        self._pending = None
        self._last_error = False

    def _load(self):
        if not self._vault.path.exists():
            return None
        try:
            with closing(sqlite3.connect(self._vault.path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_TABLE,)).fetchone():
                    return None
                row = db.execute(f"SELECT sealed FROM {_TABLE} WHERE id=1").fetchone()
            if not row:
                return None
            if self._vault.state != "ready":
                raise LedgerError("LEDGER_AUTH_REQUIRED")
            item = self._vault.unseal(_BINDING, row[0])
            if (not isinstance(item, dict) or set(item) not in (
                    {"id", "access", "refresh", "expires_at"},
                    {"id", "access", "refresh", "expires_at", "generation"})
                    or ("generation" in item and (not isinstance(item["generation"], str)
                        or not re.fullmatch(r"[0-9a-f]{32}", item["generation"])))
                    or not _clean(item["id"]) or not _clean(item["access"])
                    or (item["refresh"] is not None and not _clean(item["refresh"]))
                    or type(item["expires_at"]) is not int):
                raise LedgerError("LEDGER_AUTH_REQUIRED")
            return item
        except (VaultError, sqlite3.Error, OSError, ValueError):
            raise LedgerError("LEDGER_AUTH_REQUIRED") from None

    def _save(self, client_id, response, previous_refresh=None, *, generation=None):
        if not isinstance(response, dict):
            raise LedgerError("LEDGER_BAD_RESPONSE")
        token, seconds = response.get("access_token"), response.get("expires_in")
        refresh = response.get("refresh_token", previous_refresh)
        scope = response.get("scope")
        if (not _clean(client_id) or not _clean(token) or (refresh is not None and not _clean(refresh))
                or type(seconds) not in (int, str) or not re.fullmatch(r"[0-9]{1,7}", str(seconds))
                or not 1 <= int(seconds) <= 2678400
                or str(response.get("token_type", "")).lower() != "bearer"
                or (scope is not None and scope != _TOOL_SCOPE)):
            raise LedgerError("LEDGER_BAD_RESPONSE")
        material = {"id": client_id, "access": token, "refresh": refresh,
                    "expires_at": int(self._wall()) + int(seconds)}
        if generation is not None:
            if not isinstance(generation, str) or not re.fullmatch(r"[0-9a-f]{32}", generation):
                raise LedgerError("LEDGER_BAD_RESPONSE")
            material["generation"] = generation
        try:
            sealed = self._vault.seal(_BINDING, material)
            with closing(self._vault.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(f"CREATE TABLE IF NOT EXISTS {_TABLE} (id INTEGER PRIMARY KEY CHECK(id=1), sealed BLOB NOT NULL)")
                db.execute(f"INSERT INTO {_TABLE} VALUES (1,?) ON CONFLICT(id) DO UPDATE SET sealed=excluded.sealed", (sealed,))
        except (VaultError, sqlite3.Error, OSError, ValueError):
            raise LedgerError("LEDGER_AUTH_REQUIRED") from None
        return token

    def _get_pending(self):
        if self._pending and self._pending["until"] <= self._clock():
            self._pending = None
        return self._pending

    def status(self):
        out = {"authorization": "not_connected", "oauth_available": self._vault.state == "ready"}
        with self._state_lock:
            if self._get_pending():
                out["authorization"] = "pending"
                return out
            if self._last_error:
                out["authorization"] = "error"
        try:
            item = self._load()
        except LedgerError:
            out["authorization"] = "error"
            return out
        if item:
            out.update(authorization="connected" if item["expires_at"] > self._wall() else "expired",
                       expires_at=item["expires_at"], can_refresh=bool(item["refresh"]))
        return out

    def start(self):
        if self._vault.state != "ready":
            raise LedgerError("LEDGER_AUTH_REQUIRED")
        if not self._operation.acquire(blocking=False):
            raise LedgerError("LEDGER_LIMITED")
        try:
            with self._state_lock:
                previous = self._get_pending()
                if previous:
                    return {"url": previous["url"]}
            # Validate any prior encrypted record before creating a replacement authorization.
            self._load()
            state = secrets.token_urlsafe(32)
            verifier = secrets.token_urlsafe(48)
            challenge = urlsafe_b64encode(sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
            register = self._post("/oauth2/register", {
                "client_name": "BeyondPrice Local", "redirect_uris": [self._redirect],
                "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            })
            cid = register.get("client_id") if isinstance(register, dict) else None
            if not _clean(cid):
                raise LedgerError("LEDGER_BAD_RESPONSE")
            url = f"https://{_HOST}/oauth2/authorize?" + urlencode({
                "response_type": "code", "client_id": cid, "redirect_uri": self._redirect,
                "state": state, "scope": _TOOL_SCOPE, "resource": MCP_URL,
                "code_challenge": challenge, "code_challenge_method": "S256",
            })
            with self._state_lock:
                self._last_error = False
                self._pending = {"state": state, "verifier": verifier, "id": cid,
                                 "url": url, "until": self._clock() + _TTL}
            return {"url": url}
        finally:
            self._operation.release()

    def callback(self, query):
        if not isinstance(query, dict):
            return False
        state, code = _field(query, "state"), _field(query, "code")
        if not state or not _STATE.fullmatch(state) or not self._operation.acquire(blocking=False):
            return False
        try:
            with self._state_lock:
                pending = self._get_pending()
                if not pending or not compare_digest(pending["state"], state):
                    return False
                self._pending = None  # Claim exactly once, including decline and exchange failure.
                self._last_error = True
            if "error" in query or not _clean(code):
                return False
            try:
                response = self._post("/oauth2/token", {
                    "grant_type": "authorization_code", "code": code, "redirect_uri": self._redirect,
                    "client_id": pending["id"], "code_verifier": pending["verifier"],
                })
                # A provider client ID identifies an application, not a grant.
                # Renew the local authorization generation only on a new grant.
                self._save(pending["id"], response, generation=secrets.token_hex(16))
            except LedgerError:
                return False
            with self._state_lock:
                self._last_error = False
            return True
        finally:
            self._operation.release()

    def disconnect(self, clear_snapshot):
        """Serialize local removal with token exchange and refresh."""
        if self._vault.state != "ready":
            raise LedgerError("LEDGER_AUTH_REQUIRED")
        if not self._operation.acquire(blocking=False):
            raise LedgerError("LEDGER_LIMITED")
        try:
            with self._state_lock:
                clear_snapshot(_TABLE)
                self._pending = None
                self._last_error = False
        except (sqlite3.Error, VaultError):
            raise LedgerError("LEDGER_UNAVAILABLE") from None
        finally:
            self._operation.release()

    def access_key(self):
        """Renew for a manual read or a previously selected ledger."""
        item = self._load()
        if not item:
            return None
        if item["expires_at"] > self._wall():
            return item["access"]
        if not item["refresh"]:
            raise LedgerError("LEDGER_AUTH_REQUIRED")
        if not self._operation.acquire(blocking=False):
            raise LedgerError("LEDGER_LIMITED")
        try:
            item = self._load()
            if not item or not item["refresh"]:
                raise LedgerError("LEDGER_AUTH_REQUIRED")
            if item["expires_at"] > self._wall():
                return item["access"]
            response = self._post("/oauth2/token", {
                "grant_type": "refresh_token", "refresh_token": item["refresh"], "client_id": item["id"],
            })
            return self._save(item["id"], response, item["refresh"],
                              generation=item.get("generation"))
        finally:
            self._operation.release()
