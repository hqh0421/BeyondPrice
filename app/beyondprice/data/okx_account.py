"""Explicit-regional, read-only OKX trading-account balance reader.

The server owns credentials. This module never caches or logs account data.
No funding account, positions, financial execution or transfer APIs are present.
"""

from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
from hmac import digest
from http.client import HTTPSConnection, HTTPException
import json
import re
from threading import Lock
from time import monotonic
from types import MappingProxyType

HOSTS = MappingProxyType({
    "global": "openapi.okx.com",
    "us-au": "us.okx.com",
    "eea": "eea.okx.com",
})
_CONFIG = "/api/v5/account/config"
_BALANCE = "/api/v5/account/balance?ccy=BTC,USDT"
_MAX_BODY = 192 * 1024
_TIMEOUT = 5
_COOLDOWN = 3
_ASCII_CREDENTIAL = re.compile(r"^[\x21-\x7e]{1,256}$")
_DECIMAL = re.compile(r"^-?[0-9]{1,40}(?:\.[0-9]{1,40})?$")
_TIME = re.compile(r"^[0-9]{13}$")
_CURRENCIES = frozenset({"BTC", "USDT"})
_PERMISSIONS = ("read_only", "trade", "withdraw")
_PROVIDER_ERRORS = MappingProxyType({
    "50011": "OKX_ACCOUNT_RATE_LIMIT",
    "50101": "OKX_ACCOUNT_ENVIRONMENT",
    "50102": "OKX_ACCOUNT_CLOCK",
    "50105": "OKX_ACCOUNT_PASSPHRASE",
    "50108": "OKX_ACCOUNT_ENVIRONMENT",
    "50109": "OKX_ACCOUNT_ENVIRONMENT",
    "50110": "OKX_ACCOUNT_IP",
    "50111": "OKX_ACCOUNT_KEY",
    "50112": "OKX_ACCOUNT_CLOCK",
    "50113": "OKX_ACCOUNT_SIGNATURE",
})


class OKXAccountError(Exception):
    """Contains a bounded local code, not upstream error text."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _utc_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _decimal(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not _DECIMAL.fullmatch(value):
        raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
    return value


def _provider_time(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not _TIME.fullmatch(value):
        raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
    try:
        return (
            datetime.fromtimestamp(int(value) / 1000, timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
    except (OverflowError, OSError, ValueError):
        raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE") from None


def _unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _reject_constant(_):
    raise ValueError("unsupported constant")


class OKXReadAccount:
    def __init__(self, *, region, api_key, api_secret, passphrase, simulated=False):
        if not isinstance(region, str) or region not in HOSTS:
            raise OKXAccountError("OKX_ACCOUNT_REGION_REQUIRED")
        if not all(isinstance(v, str) and _ASCII_CREDENTIAL.fullmatch(v)
                   for v in (api_key, api_secret, passphrase)) or type(simulated) is not bool:
            raise OKXAccountError("OKX_ACCOUNT_INVALID_CONFIGURATION")
        if simulated and region != "global":
            # Deliberately do not guess a demo/production mapping for regional hosts.
            raise OKXAccountError("OKX_ACCOUNT_INVALID_CONFIGURATION")
        self._host = HOSTS[region]
        self._region = region
        self._key = api_key
        self._secret = api_secret.encode("ascii")
        self._passphrase = passphrase
        self._simulated = simulated
        self._lock = Lock()
        self._next = 0.0

    def _get(self, target):
        if target not in (_CONFIG, _BALANCE):
            raise OKXAccountError("OKX_ACCOUNT_INVALID_CONFIGURATION")
        stamp = _utc_iso()
        prehash = (stamp + "GET" + target).encode("ascii")
        signed = b64encode(digest(self._secret, prehash, sha256)).decode("ascii")
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "OK-ACCESS-KEY": self._key,
            "OK-ACCESS-SIGN": signed,
            "OK-ACCESS-TIMESTAMP": stamp,
            "OK-ACCESS-PASSPHRASE": self._passphrase,
        }
        if self._simulated:
            headers["x-simulated-trading"] = "1"
        conn = None
        try:
            # Direct stdlib HTTPS: no inherited HTTP proxies or redirect following.
            conn = HTTPSConnection(self._host, port=443, timeout=_TIMEOUT)
            conn.request("GET", target, headers=headers)
            response = conn.getresponse()
            if response.status == 429:
                raise OKXAccountError("OKX_ACCOUNT_RATE_LIMIT")
            denied_http = response.status in (400, 401, 403)
            if response.status != 200 and not denied_http:
                raise OKXAccountError("OKX_ACCOUNT_UPSTREAM_UNAVAILABLE")
            if response.headers.get_content_type() != "application/json":
                raise OKXAccountError("OKX_ACCOUNT_DENIED" if denied_http else "OKX_ACCOUNT_INVALID_RESPONSE")
            size = response.getheader("Content-Length")
            if size is not None and (len(size) > 7 or not size.isascii() or not size.isdigit()
                                     or int(size) > _MAX_BODY):
                raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
            raw = bytearray()
            deadline = monotonic() + _TIMEOUT
            while len(raw) <= _MAX_BODY and monotonic() < deadline:
                block = response.read1(min(8192, _MAX_BODY + 1 - len(raw)))
                if not block:
                    break
                raw.extend(block)
            else:
                raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
            if size is not None and len(raw) != int(size):
                raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
            doc = json.loads(raw, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
        except (OSError, HTTPException):
            raise OKXAccountError("OKX_ACCOUNT_UPSTREAM_UNAVAILABLE") from None
        except (UnicodeError, ValueError, RecursionError):
            raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE") from None
        finally:
            if conn is not None:
                conn.close()
        if not isinstance(doc, dict):
            raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
        code = doc.get("code")
        if denied_http or code != "0":
            # Allowlisted diagnostics only: never expose upstream messages, headers or body.
            raise OKXAccountError(_PROVIDER_ERRORS.get(code, "OKX_ACCOUNT_DENIED")
                                  if isinstance(code, str) else "OKX_ACCOUNT_DENIED" if denied_http
                                  else "OKX_ACCOUNT_INVALID_RESPONSE")
        data = doc.get("data")
        if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
            raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
        return data[0]

    def balances(self):
        """Read exactly BTC and USDT balances; absence is not represented as zero."""
        if not self._lock.acquire(blocking=False):
            raise OKXAccountError("OKX_ACCOUNT_RATE_LIMIT")
        try:
            now = monotonic()
            if now < self._next:
                raise OKXAccountError("OKX_ACCOUNT_RATE_LIMIT")
            self._next = now + _COOLDOWN
            # Recheck the scope every time; do not trust a config label or cache.
            raw_permissions = self._get(_CONFIG).get("perm")
            permissions = raw_permissions.split(",") if isinstance(raw_permissions, str) else []
            if (not 1 <= len(permissions) <= len(_PERMISSIONS)
                    or len(set(permissions)) != len(permissions)
                    or not set(permissions).issubset(_PERMISSIONS)
                    or "read_only" not in permissions):
                raise OKXAccountError("OKX_ACCOUNT_READ_PERMISSION_REQUIRED")
            account = self._get(_BALANCE)
            details = account.get("details")
            if not isinstance(details, list) or len(details) > len(_CURRENCIES):
                raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
            rows = {}
            for row in details:
                if not isinstance(row, dict):
                    raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
                currency = row.get("ccy")
                if not isinstance(currency, str) or currency not in _CURRENCIES or currency in rows:
                    raise OKXAccountError("OKX_ACCOUNT_INVALID_RESPONSE")
                rows[currency] = {
                    "currency": currency,
                    "equity": _decimal(row.get("eq")),
                    "available": _decimal(row.get("availBal")),
                    "provider_updated_at": _provider_time(row.get("uTime")),
                }
            return {
                "source": "OKX_ACCOUNT_READ_ONLY",
                "region": self._region,
                "simulated": self._simulated,
                "retrieved_at": _utc_iso(),
                "currencies": sorted(_CURRENCIES),
                "key_permissions": [p for p in _PERMISSIONS if p in permissions],
                "balances": [rows[currency] for currency in sorted(rows)],
            }
        finally:
            self._lock.release()
