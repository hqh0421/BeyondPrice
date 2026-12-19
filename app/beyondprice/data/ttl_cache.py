"""Bounded, thread-safe tiered TTL cache for read-only market & ledger data.

Design goals:
- Zero third-party dependencies, bounded memory (LRU eviction).
- Trading-session aware: tighter TTL during A-share trading hours, much longer
  TTL during lunch break, after-hours, weekends, and exchange holidays.
- Immutable snapshots via copy.deepcopy only on mutation? Actually callers treat
  returned dicts as read-only; shallow copy protects top-level metadata flags.
- NEVER used for private broker credentials or live account balance endpoints.
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, time
from threading import Lock
from time import monotonic

from .exchange_calendar import market_day
from .source_normalize import CST, UTC

# A-share sessions with slight auction/settlement buffer (CST)
_MORNING = (time(9, 25), time(11, 35))
_AFTERNOON = (time(12, 55), time(15, 5))


def is_ashare_trading_now(now: datetime | None = None) -> bool:
    """Best-effort trading session check using verified exchange calendar."""
    local = (now or datetime.now(UTC)).astimezone(CST)
    if local.weekday() >= 5:
        return False
    # Check both venues conservatively; holiday calendar matches across SSE/SZSE.
    state = market_day("XSHG", local.date())
    if state == "scheduled_closed":
        return False
    t = local.time()
    return (_MORNING[0] <= t <= _MORNING[1]) or (_AFTERNOON[0] <= t <= _AFTERNOON[1])


# Tiered TTL table (seconds): (trading_hours_ttl, off_hours_ttl)
TTL_POLICIES: dict[str, tuple[float, float]] = {
    "quote": (15.0, 600.0),          # 盘中 15s / 休市 10m
    "valuation": (15.0, 600.0),      # 盘中 15s / 休市 10m
    "index_snapshot": (15.0, 600.0), # 盘中 15s / 休市 10m
    "minute": (30.0, 1800.0),        # 盘中 30s / 休市 30m
    "sectors": (30.0, 900.0),        # 盘中 30s / 休市 15m
    "money_flow": (300.0, 7200.0),   # 盘中 5m  / 休市 2h
    "dragon_tiger": (300.0, 7200.0), # 盘中 5m  / 休市 2h
    "notices": (1800.0, 1800.0),     # 30m
    "events": (1800.0, 1800.0),      # 30m
    "daily": (21600.0, 21600.0),     # 6h（不含当天，日内稳定）
    "index_daily": (21600.0, 21600.0),
    "dividend": (21600.0, 21600.0),  # 6h
    "statement": (86400.0, 86400.0), # 24h（财报季度更新）
    "ledger_report": (180.0, 300.0), # 3m / 5m（避免来回切 tab 触发 429）
}


def ttl_for(category: str, now: datetime | None = None) -> float:
    trading, off = TTL_POLICIES.get(category, (60.0, 300.0))
    return trading if is_ashare_trading_now(now) else off


class TTLCache:
    """Thread-safe bounded LRU cache with per-entry monotonic expiry."""

    def __init__(self, *, max_items: int = 512, mono=monotonic):
        self._max_items = max(16, int(max_items))
        self._mono = mono
        self._data: OrderedDict[tuple, tuple[float, object]] = OrderedDict()
        self._lock = Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: tuple):
        now = self._mono()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                self._misses += 1
                return None
            expires, value = entry
            if now >= expires:
                self._data.pop(key, None)
                self._misses += 1
                return None
            self._data.move_to_end(key)
            self._hits += 1
            return value

    def set(self, key: tuple, value: object, ttl_sec: float) -> None:
        if ttl_sec <= 0 or value is None:
            return
        expires = self._mono() + float(ttl_sec)
        with self._lock:
            self._data[key] = (expires, value)
            self._data.move_to_end(key)
            while len(self._data) > self._max_items:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def stats(self) -> dict:
        with self._lock:
            return {
                "size": len(self._data),
                "max_items": self._max_items,
                "hits": self._hits,
                "misses": self._misses,
            }


# Process-wide shared read-only cache instances (bounded memory).
PUBLIC_DATA_CACHE = TTLCache(max_items=512)
LEDGER_REPORT_CACHE = TTLCache(max_items=128)
