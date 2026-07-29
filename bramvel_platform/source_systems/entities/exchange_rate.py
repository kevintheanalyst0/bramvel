"""Exchange rate reference data — one monthly snapshot per currency.

Master-with-monthly-snapshot class: each month's file carries the rate as of
that month for every currency, so downstream SCD2 handling has a real history
to reconstruct. The reporting currency (EUR) always converts at 1.0.

Baseline rates below are illustrative starting points for the seeded random
walk — real-world currency reference facts, not Bramvel business figures, so
they are not sourced from docs/business/parameters.md.
"""

from datetime import date

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_BASE_RATE_TO_EUR = {
    "MXN": 0.048,
    "COP": 0.00021,
    "CLP": 0.00095,
}
_MONTHLY_VOLATILITY = 0.015


def _month_starts(start: date, end: date) -> list[date]:
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(date(year, month, 1))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


def generate(rng: np.random.Generator) -> dict[date, pl.DataFrame]:
    """One DataFrame per month, keyed by that month's first day."""
    months = _month_starts(parameters.HISTORY_START, parameters.HISTORY_END)
    currencies = sorted({c.currency for c in parameters.COUNTRIES})
    rate = {code: _BASE_RATE_TO_EUR.get(code, 1.0) for code in currencies}

    snapshots: dict[date, pl.DataFrame] = {}
    for month in months:
        rows = []
        for code in currencies:
            if code != parameters.REPORTING_CURRENCY:
                rate[code] *= 1 + rng.normal(0, _MONTHLY_VOLATILITY)
            rows.append(
                {
                    "snapshot_date": month,
                    "currency_code": code,
                    "rate_to_eur": 1.0
                    if code == parameters.REPORTING_CURRENCY
                    else round(rate[code], 8),
                }
            )
        snapshots[month] = pl.DataFrame(rows)
    return snapshots
