"""Docker-only entry point; Compose publishes the same port on host loopback."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys


def main():
    if not Path("/.dockerenv").is_file():
        sys.exit("For native use, run python -m beyondprice.server instead.")
    port = int(os.environ.get("BP_PORT", "8765"))
    if not 1024 <= port <= 65535:
        sys.exit("BP_PORT must be between 1024 and 65535.")
    if sys.argv[1:] == ["check"]:
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            conn.request("GET", "/api/v1/ready")
            response = conn.getresponse()
            if response.status != 200 or json.load(response).get("status") != "ready":
                sys.exit("Workspace not ready")
        finally:
            conn.close()
        return
    if sys.argv[1:]:
        sys.exit("Expected no arguments or 'check'.")

    from beyondprice.server import serve

    os.umask(0o077)
    serve(Path("/var/lib/beyondprice/research.sqlite3"), port, bind_host="0.0.0.0",
          log_dir=Path("/var/log/beyondprice"), logs_enabled=os.environ.get("BP_OPERATIONAL_LOGS", "1") != "0",
          logs_console=True)


if __name__ == "__main__":
    main()
