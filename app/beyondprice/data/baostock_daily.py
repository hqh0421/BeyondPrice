"""Bounded, read-only BaoStock daily capture adapter for the local desktop."""

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re

from .source_normalize import CST, UTC, ContractError, _instant, _values

MAX_BYTES = 128 * 1024
WINDOW_DAYS = 30
MAX_AGE = timedelta(days=3)
FORMAT = "bp-baostock-daily-v1"
FIELDS = ("date", "code", "open", "high", "low", "close", "volume", "amount",
          "adjustflag", "tradestatus")


class BaoStockDailyError(ValueError):
    """For outward use; never includes a path, payload, or SDK error."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _invalid():
    return BaoStockDailyError("BAOSTOCK_DAILY_INVALID")


def provider_code(symbol):
    # A shares only; do not misread an index, B share, ETF, or convertible bond.
    if type(symbol) is not str or not re.fullmatch(
        r"(?:(?:600|601|603|605|688|689)[0-9]{3}\.SH|"
        r"(?:000|001|002|003|300|301)[0-9]{3}\.SZ)", symbol
    ):
        raise BaoStockDailyError("BAOSTOCK_DAILY_UNAVAILABLE")
    digits, venue = symbol.split(".")
    return f"{venue.lower()}.{digits}"


def _only_unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise _invalid()
    return values


def normalize_daily(capture, symbol, now):
    """Validate exact source, stock scope, local receipt time and raw share bars."""
    expected_code = provider_code(symbol)
    try:
        now = _instant(now)
        if (type(capture) is not dict or set(capture) != {
            "format", "instrument_id", "security_type", "captured_at", "records",
        } or capture["format"] != FORMAT or capture["security_type"] != "1"):
            raise _invalid()
        if capture["instrument_id"] != symbol:
            raise BaoStockDailyError("BAOSTOCK_DAILY_UNAVAILABLE")
        token = capture["captured_at"]
        if type(token) is not str or not re.fullmatch(
            r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", token
        ):
            raise _invalid()
        captured = _instant(datetime.fromisoformat(token))
        if captured > now:
            raise _invalid()
        if now - captured > MAX_AGE:
            raise BaoStockDailyError("BAOSTOCK_DAILY_STALE")
        end = captured.astimezone(CST).date()
        start = end - timedelta(days=WINDOW_DAYS)
        records = capture["records"]
        if type(records) is not list or not 0 <= len(records) <= WINDOW_DAYS:
            raise _invalid()
        indexed = {}
        for row in records:
            if (type(row) is not list or len(row) != len(FIELDS)
                    or any(type(v) is not str or len(v) > 48 for v in row)
                    or row[1] != expected_code or row[8] != "3"
                    or row[9] not in {"0", "1"}):
                raise _invalid()
            trading_day = date.fromisoformat(row[0])
            if row[0] != trading_day.isoformat() or not start <= trading_day < end or trading_day.weekday() >= 5:
                raise _invalid()
            if trading_day in indexed:
                raise _invalid()
            # A suspended security can carry a previous close; it is not a trade bar.
            if row[9] == "0":
                indexed[trading_day] = None
                continue
            if not all(re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,12})?", v) for v in row[2:8]):
                raise _invalid()
            values = _values(*row[2:8])
            if values["volume"] != values["volume"].to_integral_value() or not values["volume"]:
                raise _invalid()
            indexed[trading_day] = {
                **{key: format(value, "f") for key, value in values.items()},
                "trading_date": row[0],
                "effective_available_at": None,
            }
        rows = [indexed[day] for day in sorted(indexed) if indexed[day] is not None]
        if not rows:
            raise BaoStockDailyError("BAOSTOCK_DAILY_UNAVAILABLE")
        return {
            "synthetic": False, "source": "BaoStock", "market": "CN_A",
            "instrument_id": symbol, "venue": "XSHG" if symbol.endswith(".SH") else "XSHE",
            "currency": "CNY", "kind": "daily", "interval": "1d", "adjust": "none",
            "quantity_unit": "share", "provider_batch_at": None, "received_at": token,
            "items": rows,
        }
    except BaoStockDailyError:
        raise
    except (ValueError, TypeError, OverflowError, ContractError):
        raise _invalid() from None


def read_daily(path, symbol, now=None):
    """Read one explicit, administratively mounted file; never discover files."""
    if not path:
        raise BaoStockDailyError("BAOSTOCK_DAILY_UNAVAILABLE")
    path = Path(path)
    try:
        if not path.is_file():
            raise BaoStockDailyError("BAOSTOCK_DAILY_UNAVAILABLE")
        with path.open("rb") as stream:
            payload = stream.read(MAX_BYTES + 1)
        if not 0 < len(payload) <= MAX_BYTES:
            raise _invalid()
        capture = json.loads(payload.decode("utf-8"), object_pairs_hook=_only_unique)
    except BaoStockDailyError:
        raise
    except OSError:
        raise BaoStockDailyError("BAOSTOCK_DAILY_UNAVAILABLE") from None
    except (ValueError, RecursionError):
        raise _invalid() from None
    return normalize_daily(capture, symbol, now if now is not None else datetime.now(UTC))
