"""Fetch one BaoStock symbol via an existing trusted SDK and create a local snapshot."""

import argparse
import contextlib
from datetime import datetime, timedelta
import importlib.metadata
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

# The parent/worker both use isolated Python (-I); only expose this repository's app.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from beyondprice.data.baostock_daily import (
    BaoStockDailyError, FIELDS, FORMAT, MAX_BYTES, WINDOW_DAYS, normalize_daily, provider_code,
)
from beyondprice.data.source_normalize import CST, UTC

TIMEOUT_SECONDS = 20
WORKER = "--local-fetch-worker"


def _rows(result, fields, maximum):
    if result.error_code != "0" or tuple(result.fields) != tuple(fields):
        raise ValueError("BAOSTOCK_UPSTREAM_REJECTED")
    rows = []
    while result.next():
        if result.error_code != "0" or len(rows) >= maximum:
            raise ValueError("BAOSTOCK_UPSTREAM_REJECTED")
        rows.append(result.get_row_data())
    if result.error_code != "0":
        raise ValueError("BAOSTOCK_UPSTREAM_REJECTED")
    return rows


def _fetch(symbol):
    code = provider_code(symbol)
    started = datetime.now(CST).date()
    try:
        importlib.metadata.version("baostock")
        import baostock
        from baostock.common import contants
    except ImportError:
        raise ValueError("BAOSTOCK_SDK_NOT_INSTALLED") from None

    # This is BaoStock's public native protocol, not an HTTPS endpoint.
    # Use the fixed distribution default and documented guest login only.
    if (contants.BAOSTOCK_SERVER_IP, contants.BAOSTOCK_SERVER_PORT) != ("public-api.baostock.com", 10030):
        raise ValueError("BAOSTOCK_UNEXPECTED_ENDPOINT")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        login = baostock.login()
        if login.error_code != "0":
            raise ValueError("BAOSTOCK_UPSTREAM_REJECTED")
        try:
            profile = baostock.query_stock_basic(code=code)
            basic = _rows(profile, ("code", "code_name", "ipoDate", "outDate", "type", "status"), 1)
            if len(basic) != 1 or basic[0][0] != code or basic[0][4] != "1":
                raise ValueError("BAOSTOCK_SYMBOL_UNAVAILABLE")
            result = baostock.query_history_k_data_plus(
                code, ",".join(FIELDS),
                start_date=(started - timedelta(days=WINDOW_DAYS)).isoformat(),
                end_date=(started - timedelta(days=1)).isoformat(), frequency="d", adjustflag="3",
            )
            rows = _rows(result, FIELDS, WINDOW_DAYS)
        finally:
            baostock.logout()

    now = datetime.now(UTC)
    if now.astimezone(CST).date() != started:
        raise ValueError("BAOSTOCK_DATE_CHANGED")
    data = {"format": FORMAT, "instrument_id": symbol, "security_type": "1",
            "captured_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"), "records": rows}
    normalize_daily(data, symbol, now)
    return data


def _worker(symbol, temporary_path):
    try:
        payload = json.dumps(_fetch(symbol), ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()
        if not 0 < len(payload) <= MAX_BYTES:
            return 2
        with Path(temporary_path).open("wb") as file:
            file.write(payload)
        return 0
    except Exception:
        # The parent only needs a safe status, not amount, path, or server content.
        return 2


def main():
    if len(sys.argv) == 4 and sys.argv[1] == WORKER:
        return _worker(sys.argv[2], sys.argv[3])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol", help="one SH/SZ stock code, e.g. 600000.SH")
    parser.add_argument("--output", type=Path, required=True,
                        help="new JSON file in an existing authorized local directory; never overwritten")
    args = parser.parse_args()
    try:
        provider_code(args.symbol)
        importlib.metadata.version("baostock")
    except (BaoStockDailyError, importlib.metadata.PackageNotFoundError) as exc:
        print(exc.code if isinstance(exc, BaoStockDailyError) else "BAOSTOCK_SDK_NOT_INSTALLED", file=sys.stderr)
        return 2

    out = args.output
    if out.suffix.lower() != ".json" or not out.parent.is_dir() or out.exists() or out.is_symlink():
        print("BAOSTOCK_OUTPUT_NOT_NEW", file=sys.stderr)
        return 2

    try:
        with tempfile.TemporaryDirectory(prefix="bp-baostock-", dir=out.parent) as temporary:
            staged = Path(temporary) / "capture.json"
            with staged.open("xb"):
                pass
            # Child process hard deadline also bounds SDK blocking sends/reads/logout.
            process = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), WORKER, args.symbol, str(staged)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=TIMEOUT_SECONDS, check=False,
            )
            if process.returncode != 0:
                print("BAOSTOCK_FETCH_UNAVAILABLE", file=sys.stderr)
                return 2
            from beyondprice.data.baostock_daily import read_daily
            verified = read_daily(staged, args.symbol)
            # A hard link publishes complete data atomically and never overwrites,
            # including when another writer creates the name after validation.
            os.link(staged, out)
        print(json.dumps({"source": "BaoStock", "instrument_id": args.symbol,
                          "days": len(verified["items"]), "received_at": verified["received_at"]}))
        return 0
    except subprocess.TimeoutExpired:
        print("BAOSTOCK_FETCH_TIMEOUT", file=sys.stderr)
    except (OSError, BaoStockDailyError):
        print("BAOSTOCK_CAPTURE_FAILED", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
