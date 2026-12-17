"""Synthetic release BP-DEMO-1. No external data, keys, or account access.

This fixture release is immutable: a future fixture must carry a new release and
preserve this version's retrieval or return an explicit unavailable result.
"""

RELEASE = "bp-demo-1"
DEFAULT_AS_OF = "2026-12-17T07:00:00Z"
STOCK_ID = "DEMO-CN-EQUITY-A"
BTC_ID = "BTC-USDT"

INSTRUMENTS = {
    STOCK_ID: {
        "id": STOCK_ID, "name": "砚川精工（模拟）", "market": "CN_A",
        "venue": "SYNTHETIC-XSHG", "instrument_type": "equity",
        "quote_currency": "CNY", "synthetic": True,
    },
    BTC_ID: {
        "id": BTC_ID, "name": "比特币（模拟现货）", "market": "BTC",
        "venue": "SYNTHETIC-VENUE", "instrument_type": "spot",
        "quote_currency": "USDT", "synthetic": True,
    },
}

# These facts are aggregate disclosures, not a trade-date quote or live data.
STOCK_RELEASES = (
    {
        "id": "DEMO-CN-2026Q3-v1",
        "published_at": "2026-12-14T01:00:00Z",
        "effective_available_at": "2026-12-14T01:00:00Z",
        "observed_at": "2026-12-14T01:02:00Z",
        "supersedes_id": None,
        "profit": "840000000",
        "cash_flow": "538000000",
        "original_text": "【合成原文，不是真实财报】砚川精工 2026 年前三季度简表："
                         "归属母公司股东的净利润 8.40 亿元；经营活动产生的现金流量净额 "
                         "5.38 亿元（合并口径）。两项口径不完全相同，不能作为回款率。",
    },
    {
        "id": "DEMO-CN-2026Q3-v2",
        "published_at": "2026-12-18T01:00:00Z",
        "effective_available_at": "2026-12-18T01:00:00Z",
        "observed_at": "2026-12-18T01:10:00Z",
        "supersedes_id": "DEMO-CN-2026Q3-v1",
        "profit": "840000000",
        "cash_flow": "511000000",
        "original_text": "【合成原文，不是真实公告】砚川精工 2026 年前三季度更正："
                         "此前经营活动产生的现金流量净额 5.38 亿元，更正为 5.11 亿元"
                         "（合并口径）。归属母公司股东的净利润仍为 8.40 亿元。",
    },
)

# One wrong-venue and one unsettled candidate intentionally exercise hard exclusions.
# The delayed final candle fills the second expected slot only after 07:05Z.
BTC_EXPECTED_ENDS = ("2026-12-17T06:00:00Z", "2026-12-17T07:00:00Z")
BTC_ROWS = (
    {
        "id": "DEMO-BTC-SPOT-06Z", "venue": "SYNTHETIC-VENUE",
        "instrument_type": "spot", "quote_currency": "USDT",
        "bar_start_at": "2026-12-17T05:00:00Z", "bar_end_at": "2026-12-17T06:00:00Z",
        "effective_available_at": "2026-12-17T06:02:00Z", "observed_at": "2026-12-17T06:03:00Z",
        "close": "48050.25", "is_closed": True,
    },
    {
        "id": "DEMO-BTC-OTHER-07Z", "venue": "SYNTHETIC-OTHER",
        "instrument_type": "spot", "quote_currency": "USDT",
        "bar_start_at": "2026-12-17T06:00:00Z", "bar_end_at": "2026-12-17T07:00:00Z",
        "effective_available_at": "2026-12-17T07:00:00Z", "observed_at": "2026-12-17T07:00:00Z",
        "close": "49100.00", "is_closed": True,
    },
    {
        "id": "DEMO-BTC-OPEN-07Z", "venue": "SYNTHETIC-VENUE",
        "instrument_type": "spot", "quote_currency": "USDT",
        "bar_start_at": "2026-12-17T06:00:00Z", "bar_end_at": "2026-12-17T07:00:00Z",
        "effective_available_at": "2026-12-17T06:55:00Z", "observed_at": "2026-12-17T06:56:00Z",
        "close": "47910.21", "is_closed": False,
    },
    {
        "id": "DEMO-BTC-PERP-07Z", "venue": "SYNTHETIC-VENUE",
        "instrument_type": "perpetual", "quote_currency": "USDT",
        "bar_start_at": "2026-12-17T06:00:00Z", "bar_end_at": "2026-12-17T07:00:00Z",
        "effective_available_at": "2026-12-17T07:00:00Z", "observed_at": "2026-12-17T07:00:00Z",
        "close": "48100.00", "is_closed": True,
    },
    {
        "id": "DEMO-BTC-SPOT-07Z", "venue": "SYNTHETIC-VENUE",
        "instrument_type": "spot", "quote_currency": "USDT",
        "bar_start_at": "2026-12-17T06:00:00Z", "bar_end_at": "2026-12-17T07:00:00Z",
        "effective_available_at": "2026-12-17T07:05:00Z", "observed_at": "2026-12-17T07:06:00Z",
        "close": "48120.25", "is_closed": True,
    },
)
