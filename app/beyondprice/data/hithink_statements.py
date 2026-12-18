"""Narrow adapter for official HiThink A-share consolidated annual statements.

Contract: https://fuyao.aicubes.cn/docs/api-reference/financials/
The upstream envelope timestamp is the latest period end, not the fetch time.
A disclosure date is a date label, not revision history or a PIT guarantee.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from types import MappingProxyType

from .source_normalize import CST, UTC, ContractError, _instant, _ms

STATEMENT_PATHS = MappingProxyType({
    "a_income": "/api/a-share/financials/income-statements",
    "a_balance": "/api/a-share/financials/balance-sheets",
    "a_cash": "/api/a-share/financials/cash-flow-statements",
})

STATEMENT_LIMIT = 5
_SPECS = {
    "a_income": ("income", (
        "operating_income", "operating_costs", "operating_expenses", "sales_fee",
        "manage_fee", "research_and_development_expenses", "operating_profit",
        "interest_expenses", "profit_total", "income_tax_expense", "net_profit",
        "parent_holder_net_profit", "basic_eps",
    )),
    "a_balance": ("balance", (
        "assets_total", "total_current_assets", "non_current_nets_total", "cash",
        "accounts_receivable", "total_debt", "holder_equity_total",
    )),
    "a_cash": ("cash", (
        "act_cash_flow_net", "invest_cash_flow_net", "financing_cash_flow_net",
        "pay_fixed_assets_etc_cash", "pay_dividends_profits_interest_cash",
        "cash_equivalents_net_addition",
    )),
}

_SYMBOL = re.compile(r"[0-9]{6}\.(?:SH|SZ)")
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?")


def _signed_decimal(value):
    if value is None:
        return None
    if type(value) not in (str, int, Decimal):
        raise ContractError("INVALID_STATEMENT_AMOUNT")
    if isinstance(value, int) and value.bit_length() > 104:
        raise ContractError("INVALID_STATEMENT_AMOUNT")
    raw = str(value)
    if len(raw) > 64 or not _NUMBER.fullmatch(raw):
        raise ContractError("INVALID_STATEMENT_AMOUNT")
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        raise ContractError("INVALID_STATEMENT_AMOUNT") from None
    if not amount.is_finite() or abs(amount.adjusted()) > 30 or abs(amount.as_tuple().exponent) > 30:
        raise ContractError("INVALID_STATEMENT_AMOUNT")
    if not amount:
        return "0"
    plain = format(amount, "f")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain


def _calendar_date(value):
    if type(value) is not int:
        raise ContractError("INVALID_STATEMENT_DATE")
    return _ms(value).astimezone(CST).date()


def normalize_statement(action, symbol, rows, batch, received):
    """Project the bounded, source-scoped response without computing new metrics.

    A missing amount or disclosure date is retained as null. A conflicting
    duplicate period is not resolved by row order, newest date, or source guess.
    "batch" is accepted for the shared HiThink transport signature, not used as
    an ingestion/disclosure time.
    """
    if not isinstance(action, str) or action not in _SPECS:
        raise ContractError("INVALID_STATEMENT_ACTION")
    if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
        raise ContractError("INVALID_STATEMENT_SCOPE")
    if type(rows) is not list or len(rows) > STATEMENT_LIMIT:
        raise ContractError("INVALID_STATEMENT_ROWS")
    if not isinstance(received, datetime):
        raise ContractError("INVALID_STATEMENT_DATE")
    fetched = _instant(received, UTC)
    today = fetched.astimezone(CST).date()
    statement_kind, fields = _SPECS[action]
    by_period = {}
    for row in rows:
        if type(row) is not dict:
            raise ContractError("INVALID_STATEMENT_ROWS")
        if (row.get("thscode") != symbol or row.get("ticker", symbol[:6]) != symbol[:6]
                or row.get("currency") != "CNY" or row.get("period") != "annual"
                or row.get("fiscal_period") not in ("FY", "Q4")):
            raise ContractError("INVALID_STATEMENT_SCOPE")
        ended = _calendar_date(row.get("period_end_ms"))
        year = row.get("fiscal_year")
        if (type(year) is not int or year != ended.year
                or (ended.month, ended.day) != (12, 31) or ended > today):
            raise ContractError("INVALID_STATEMENT_DATE")
        disclosure_value = row.get("report_date_ms")
        disclosure = None if disclosure_value is None else _calendar_date(disclosure_value)
        if disclosure is not None and not ended <= disclosure <= today:
            raise ContractError("INVALID_STATEMENT_DATE")
        projected = {
            "period_end": ended.isoformat(),
            "disclosed_date": disclosure.isoformat() if disclosure else None,
            "fiscal_year": year,
            **{name: _signed_decimal(row.get(name)) for name in fields},
        }
        if ended in by_period and by_period[ended] != projected:
            raise ContractError("CONFLICTING_STATEMENT_PERIOD")
        by_period[ended] = projected

    items = [by_period[day] for day in sorted(by_period, reverse=True)]
    return {
        "source": "HiThink Financial-API",
        "synthetic": False,
        "market": "CN_A",
        "instrument_id": symbol,
        "venue": "XSHG" if symbol.endswith(".SH") else "XSHE",
        "currency": "CNY",
        "amount_unit": "CNY",
        "kind": statement_kind,
        "period": "annual",
        "scope": "consolidated",
        "received_at": fetched.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "provider_batch_at": None,
        "latest_period_end": items[0]["period_end"] if items else None,
        "historical_as_of_verified": False,
        "items": items,
    }
