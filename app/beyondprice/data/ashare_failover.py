"""Fail over only to explicitly provided, independent A-share evidence."""
from datetime import datetime, time, timedelta
import json
from pathlib import Path
import re

from .ashare_public import ASharePublicFallback, PublicAShareError
from .baostock_daily import BaoStockDailyError, read_daily
from .exchange_calendar import market_day
from .source_normalize import CST, UTC

_GALAXY_KEYS = {"format", "instrument_id", "last_price", "symbol_time", "received_at"}
_GALAXY_FORMAT = "bp-galaxy-a-quote-v1"
_MAX_QUOTE_AGE = 15
_QUOTE_SESSIONS = ((time(9, 30), time(11, 30)), (time(13), time(15)))
_STAMP = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?(?:Z|[+]00:00|[+]08:00)")
_PRICE = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:[.][0-9]{1,6})?")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


def _instant(value):
    if not isinstance(value, str) or not _STAMP.fullmatch(value):
        raise ValueError()
    return datetime.fromisoformat(value).astimezone(CST)


def _session(stamp):
    for start, end in _QUOTE_SESSIONS:
        if start <= stamp.time() < end:
            return start
    return None


def _galaxy_quote(directory, symbol, venue, now):
    """A same-session market observation, not a broker login or streaming client."""
    if not directory or not re.fullmatch(r"[0-9]{6}[.](?:SH|SZ)", symbol):
        return None
    local = now.astimezone(CST)
    if market_day(venue, local.date()) != "scheduled_open" or _session(local) is None:
        return None
    try:
        path = Path(directory) / (symbol + ".json")
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            payload = stream.read(4097)
        if not 0 < len(payload) <= 4096:
            return None
        raw = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique)
        if (type(raw) is not dict or set(raw) != _GALAXY_KEYS
                or raw["format"] != _GALAXY_FORMAT or raw["instrument_id"] != symbol):
            return None
        price = raw["last_price"]
        if not isinstance(price, str) or not _PRICE.fullmatch(price) or not float(price) > 0:
            return None
        event, received = _instant(raw["symbol_time"]), _instant(raw["received_at"])
        if (not (event <= received <= local)
                or event.date() != local.date() or _session(event) != _session(local)
                or (local - event).total_seconds() > _MAX_QUOTE_AGE):
            return None
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return None
    return dict(synthetic=False, source="Galaxy AmazingData", market="CN_A", venue=venue,
                currency="CNY", kind="quote", instrument_id=symbol, last_price=price,
                symbol_time=event.isoformat(), received_at=received.isoformat(),
                provider_batch_at=None, quote_state="reported",
                freshness="source_timestamp_validated", effective_available_at=None)


def _bao_daily(path, symbol, venue, now):
    # Both routes exclude the current trading date. If the newest expected
    # session is missing, the archive remains an explicit cross-check only.
    if not path:
        return None
    local = now.astimezone(CST)
    day = local.date() - timedelta(days=1)
    for _ in range(12):
        state = market_day(venue, day)
        if state == "unknown":
            return None
        if state == "scheduled_open":
            break
        day -= timedelta(days=1)
    else:
        return None
    try:
        record = read_daily(path, symbol, now=now)
    except BaoStockDailyError:
        return None
    if record["items"][-1]["trading_date"] != day.isoformat() or any(
        market_day(venue, row["trading_date"]) != "scheduled_open" for row in record["items"]
    ):
        return None
    return record


class AShareStandby:
    def __init__(self, *, galaxy_dir=None, baostock_path=None,
                 public_fallback=None, clock=lambda: datetime.now(UTC)):
        self.galaxy_dir = galaxy_dir
        self.baostock_path = baostock_path
        self.public_fallback = public_fallback
        self._clock = clock

    def read(self, action, symbol, venue, reason):
        now = self._clock()
        # Tier 1: explicitly mounted local verified evidence (Galaxy / BaoStock).
        record = (_galaxy_quote(self.galaxy_dir, symbol, venue, now) if action == "a_quote"
                  else _bao_daily(self.baostock_path, symbol, venue, now) if action == "a_daily"
                  else None)
        if record is not None:
            return {**record, "fallback_source": "provider_failover", "fallback_reason": reason}
        # Tier 2: opt-in unauthenticated public sources in stability order
        # (Tencent -> Sina -> Eastmoney), never stitched with primary data.
        if self.public_fallback is not None:
            try:
                if action == "a_quote":
                    record = self.public_fallback.quote(symbol)
                elif action == "a_daily":
                    record = self.public_fallback.daily(symbol)
            except PublicAShareError:
                record = None
            if record is not None:
                return {**record, "fallback_source": "provider_failover", "fallback_reason": reason}
        return None

    def read_index(self, symbol, reason):
        if self.public_fallback is None:
            return None
        try:
            record = (self.public_fallback.index_snapshot() if symbol is None
                      else self.public_fallback.index_daily(symbol))
        except PublicAShareError:
            return None
        return {**record, "fallback_source": "provider_failover", "fallback_reason": reason}
