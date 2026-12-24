"""Optional authenticated AES-256-GCM encryption for local credentials."""
from contextlib import closing
import ctypes as C
from hmac import compare_digest, digest
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys

MAGIC = b"BPV1"
TAG, IV, MAX = 16, 12, 8192


class VaultError(ValueError):
    """Sanitized failure, with no input bytes or host paths."""


def _crypto():
    if sys.platform == "win32":
        base = Path(sys.base_prefix)
        paths = (d / n for d in (base, base / "DLLs", base / "lib")
                 for n in ("libcrypto-3.dll", "libcrypto-3-x64.dll", "libcrypto-3-arm64.dll"))
        path = next((p for p in paths if p.is_file()), None)
        if path is None:
            raise VaultError("crypto unavailable")
        lib = C.CDLL(str(path.resolve(strict=True)))
    elif sys.platform == "linux":
        # This is already a dependency in the pinned offline Python image.
        lib = C.CDLL("libcrypto.so.3")
    else:
        raise VaultError("crypto unavailable")
    v, i, ip = C.c_void_p, C.c_int, C.POINTER(C.c_int)
    defs = {"EVP_CIPHER_CTX_new": (v, ()), "EVP_CIPHER_CTX_free": (None, (v,)),
            "EVP_CIPHER_CTX_ctrl": (i, (v, i, i, v)), "EVP_aes_256_gcm": (v, ())}
    for op in ("Encrypt", "Decrypt"):
        defs.update({f"EVP_{op}Init_ex": (i, (v, v, v, v, v)), f"EVP_{op}Update": (i, (v, v, ip, v, i)),
                     f"EVP_{op}Final_ex": (i, (v, v, ip))})
    for name, (ret, args) in defs.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = ret, args
    return lib


def _gcm(lib, key, iv, value, aad, tag=None):
    op = "Encrypt" if tag is None else "Decrypt"
    out = C.create_string_buffer(len(value) + TAG)
    auth = C.create_string_buffer(TAG) if tag is None else C.create_string_buffer(tag, TAG)
    n = C.c_int()
    ctx = lib.EVP_CIPHER_CTX_new()
    if not ctx:
        raise VaultError("crypto unavailable")
    try:
        if (getattr(lib, f"EVP_{op}Init_ex")(ctx, lib.EVP_aes_256_gcm(), None, key, iv) != 1
                or getattr(lib, f"EVP_{op}Update")(ctx, None, C.byref(n), aad, len(aad)) != 1
                or getattr(lib, f"EVP_{op}Update")(ctx, out, C.byref(n), value, len(value)) != 1):
            raise VaultError("crypto failed")
        written = n.value
        # OpenSSL EVP AES-GCM has 12-byte default IV; 0x11 is SET_TAG and 0x10 GET_TAG.
        if tag is not None and lib.EVP_CIPHER_CTX_ctrl(ctx, 0x11, TAG, auth) != 1:
            raise VaultError("crypto failed")
        if getattr(lib, f"EVP_{op}Final_ex")(ctx, C.byref(out, written), C.byref(n)) != 1:
            raise VaultError("credential authentication failed")
        if tag is None and lib.EVP_CIPHER_CTX_ctrl(ctx, 0x10, TAG, auth) != 1:
            raise VaultError("crypto failed")
        return out.raw[:written+n.value] + (auth.raw if tag is None else b"")
    finally:
        C.memset(out, 0, len(out))
        lib.EVP_CIPHER_CTX_free(ctx)


def _master(path, workspace):
    src = Path(path)
    if not src.is_absolute() or src.is_symlink():
        raise VaultError("invalid master")
    src = src.resolve(strict=True)
    if src.is_relative_to(workspace) or not src.is_file():
        raise VaultError("invalid master")
    with src.open("rb") as handle:
        mode = os.fstat(handle.fileno()).st_mode
        if not stat.S_ISREG(mode) or (os.name == "posix" and mode & 0o077):
            raise VaultError("invalid master permissions")
        secret = handle.read(33)
    if len(secret) != 32:
        raise VaultError("invalid master")
    return secret


class CredentialVault:
    def __init__(self, workspace: Path):
        workspace = workspace.resolve()
        self.path = workspace / "credential-vault.sqlite3"
        persisted = self.path.exists()
        self.state = "locked" if persisted else "disabled"
        source = os.getenv("BP_CREDENTIAL_MASTER_FILE")
        if not source:
            return
        self.state = "locked"
        try:
            master = _master(source, workspace)
            check = digest(master, b"BeyondPrice local vault key verifier v1", "sha256")
            crypto = _crypto()
            with closing(self.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS vault_key_verifier (id INTEGER PRIMARY KEY CHECK(id=1), digest BLOB NOT NULL)")
                row = db.execute("SELECT digest FROM vault_key_verifier WHERE id=1").fetchone()
                if row is not None and (not isinstance(row[0], bytes) or not compare_digest(row[0], check)):
                    return
                if row is None:
                    # A damaged or incomplete backup must never silently reinitialize.
                    if persisted:
                        db.rollback()
                        return
                    models = workspace / "model-settings.sqlite3"
                    if models.exists():
                        with closing(sqlite3.connect(models.as_uri() + "?mode=ro", uri=True, timeout=3)) as old:
                            if old.execute("SELECT 1 FROM sqlite_master WHERE name='model_vault_secrets'").fetchone():
                                if old.execute("SELECT 1 FROM model_vault_secrets LIMIT 1").fetchone():
                                    db.rollback()
                                    return
                    db.execute("INSERT INTO vault_key_verifier VALUES (1,?)", (check,))
                # This table has been mandatory since BPV1. A correct key is not
                # enough to trust an incomplete/corrupt backup; never create its
                # missing account table on reopen, or other callers can report
                # the vault ready despite lost account records.
                if persisted:
                    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                      "AND name='vault_okx_accounts'").fetchone():
                        db.rollback()
                        return
                    db.execute("SELECT id,label,region,version,sealed FROM vault_okx_accounts LIMIT 0")
                else:
                    db.execute("CREATE TABLE IF NOT EXISTS vault_okx_accounts ("
                               "id TEXT PRIMARY KEY, label TEXT NOT NULL, region TEXT NOT NULL, "
                               "version TEXT NOT NULL, sealed BLOB NOT NULL)")
            self._lib, self._key = crypto, digest(master, b"BeyondPrice local vault AES-256-GCM v1", "sha256")
            self.state = "ready"
        except (OSError, sqlite3.Error, AttributeError, ValueError):
            return

    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            db.execute("PRAGMA secure_delete=ON")
        except sqlite3.Error:
            db.close()
            raise
        return db

    @staticmethod
    def _aad(binding):
        return MAGIC + json.dumps(binding, ensure_ascii=True, separators=(",", ":")).encode("ascii")

    def seal(self, binding, content):
        if self.state != "ready":
            raise VaultError("vault locked")
        value = json.dumps(content, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        if not 0 < len(value) <= MAX:
            raise VaultError("invalid credential")
        iv = os.urandom(IV)
        return MAGIC + iv + _gcm(self._lib, self._key, iv, value, self._aad(binding))

    def unseal(self, binding, sealed):
        if self.state != "ready":
            raise VaultError("vault locked")
        head = len(MAGIC) + IV
        if not isinstance(sealed, bytes) or not sealed.startswith(MAGIC) or not head + TAG < len(sealed) <= head + MAX + TAG:
            raise VaultError("invalid ciphertext")
        return json.loads(_gcm(self._lib, self._key, sealed[len(MAGIC):head], sealed[head:-TAG],
                               self._aad(binding), sealed[-TAG:]))
