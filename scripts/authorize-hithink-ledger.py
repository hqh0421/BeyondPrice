"""User-run, independent OAuth authorization for the HiThink Investment Ledger.

Run on the same machine as the browser. Never points to an old project's auth file.
The exported file contains a short-lived access token only; do not share it.
"""
from argparse import ArgumentParser
from base64 import urlsafe_b64encode
from contextlib import closing
from hashlib import sha256
from hmac import compare_digest
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

_HOST = "tzzb.10jqka.com.cn"
_MCP = "https://" + _HOST + "/mcp"
_PATH = "/bp-tzzb-callback"
_HEADER_SAFE = re.compile(r"^[\x21-\x7e]{1,4096}$")


def _post(path, content, ctype):
    with closing(HTTPSConnection(_HOST, timeout=15)) as conn:
        conn.request("POST", path, content.encode("utf-8"), {
            "Accept": "application/json", "Content-Type": ctype, "Accept-Encoding": "identity"})
        out = conn.getresponse()
        if out.status not in (200, 201):
            raise ValueError("Authorization endpoint rejected the request")
        raw = out.read(16385)
        if len(raw) > 16384:
            raise ValueError("Oversized authorization response")
        d = json.loads(raw)
        if not isinstance(d, dict):
            raise ValueError("Invalid authorization response")
        return d


def authorize(destination, port):
    if destination.exists() or destination.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Choose a new private path outside the repository")
    if not destination.parent.is_dir():
        raise ValueError("Choose a file in an existing private user directory")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = urlsafe_b64encode(sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")
    callback = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            u = urlsplit(self.path)
            if u.path != _PATH or self.headers.get("Host") != f"127.0.0.1:{server.server_port}":
                self.send_error(404)
                return
            q = parse_qs(u.query, max_num_fields=12) if len(u.query) <= 8192 and u.query.count("&") < 12 else {}
            remote_state, code = q.get("state", []), q.get("code", [])
            if (callback or len(remote_state) != 1 or not remote_state[0].isascii()
                    or not compare_digest(remote_state[0], state)):
                self.send_error(400)
                return
            if not q.get("error") and len(code) == 1 and _HEADER_SAFE.fullmatch(code[0]):
                callback["code"] = code[0]
            else:
                callback["denied"] = True
            data = b"Authorization response received. Return to your terminal."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.timeout = 0.5
        redirect = f"http://127.0.0.1:{server.server_port}{_PATH}"
        register = _post("/oauth2/register", json.dumps({
            "client_name": "BeyondPrice Local", "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        }), "application/json")
        cid = register.get("client_id")
        if not isinstance(cid, str) or not _HEADER_SAFE.fullmatch(cid):
            raise ValueError("Invalid issued client identifier")
        url = "https://" + _HOST + "/oauth2/authorize?" + urlencode({
            "response_type": "code", "client_id": cid, "redirect_uri": redirect, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256", "resource": _MCP})
        if not webbrowser.open(url, new=1):
            raise ValueError("Could not open browser for authorization")
        print("Approve the official HiThink page in your browser. Waiting up to 3 minutes.")
        limit = time.monotonic() + 180
        while not callback and time.monotonic() < limit:
            server.handle_request()
    if "code" not in callback:
        raise ValueError("Authorization was declined or timed out")
    response = _post("/oauth2/token", urlencode({
        "grant_type": "authorization_code", "code": callback["code"], "redirect_uri": redirect,
        "client_id": cid, "code_verifier": verifier,
    }), "application/x-www-form-urlencoded")
    token, expires = response.get("access_token"), response.get("expires_in")
    if (not isinstance(token, str) or not _HEADER_SAFE.fullmatch(token)
            or type(expires) not in (str, int) or not re.fullmatch(r"[0-9]{1,7}", str(expires))
            or int(expires) <= 0 or str(response.get("token_type", "")).lower() != "bearer"):
        raise ValueError("Invalid access token response")
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"access_token": token, "expires_at": int(time.time()) + int(expires)}, f)
    print("Dedicated ledger access file created. No holdings or transactions were accessed.")


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path, help="New private file outside the Git checkout")
    p.add_argument("--port", type=int, default=8766)
    args = p.parse_args()
    try:
        authorize(args.output.expanduser().resolve(), args.port)
    except Exception:  # Do not print provider bodies, tokens, callback URLs or paths with private data.
        p.exit(1, "Authorization not completed. Check the browser, local port and output path.\n")


if __name__ == "__main__":
    main()
