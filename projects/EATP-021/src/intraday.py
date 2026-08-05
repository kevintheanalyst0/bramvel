"""Intraday (hour-of-day) distribution of store transaction volume.

**Implementation choice, not fitted from data.** `core.fact_sales_transaction`
(and its source, `stg_pos__sales_transaction` / the raw `sales_transaction`
extract) carries only `transaction_date` -- a calendar day, never a
time-of-day -- confirmed directly against the generator
(`bramvel_platform/source_systems/entities/sales_transaction.py` never draws
an hour; `_extracted_at` on the raw file is the ETL run's own timestamp, not
a transaction time). There is therefore no generator timestamp this curve
could be validated against -- see roadmap/charters/EATP-021.md's acceptance
criterion, reworded for this reason before the build started (see git log),
and README.md's Limitations.

The shape below is a standard physical-retail hourly traffic curve (ramp-up
after opening, a lunchtime peak, a heavier evening peak, taper to close),
the same kind of documented implementation choice
`sales_transaction.py`'s own docstring uses elsewhere in this repository
for figures with no source data behind them (e.g. its discount-magnitude
range or promotional-line rate) -- stated plainly as an assumption rather
than presented as measured. It is expressed as a probability distribution
over the hours a format is realistically open, per store format, since
Express (smaller, more commute/top-up shopping) and Hyper (larger, more
planned/weekend shopping) have different documented roles
(`docs/business/parameters.md`'s Network table) even though neither
format's actual opening hours are recorded anywhere in docs/.

`distribute_daily_volume(daily_volume, store_format)` turns a day's
forecast transaction count into an hourly table for the dashboard.
"""

from __future__ import annotations

# Hour -> relative weight. 08:00-21:00, mass-market grocery hours. Weights
# are unnormalised; distribute_daily_volume normalises per format.
_BASE_WEIGHTS: dict[int, float] = {
    8: 0.9,
    9: 2.0,
    10: 3.4,
    11: 4.2,
    12: 5.6,
    13: 6.4,
    14: 5.2,
    15: 3.6,
    16: 3.4,
    17: 4.0,
    18: 5.8,
    19: 7.2,
    20: 6.0,
    21: 2.3,
}

# Per-format tilt applied multiplicatively to the base curve before
# renormalising: Express skews toward the two commute/top-up peaks
# (morning and early evening), Hyper skews toward the mid-afternoon/evening
# "planned big shop" window, Market sits between the two -- the base curve
# unmodified.
_FORMAT_TILT: dict[str, dict[int, float]] = {
    "express": {8: 1.4, 9: 1.3, 18: 1.3, 19: 1.4, 20: 1.1, 13: 1.15, 12: 1.1},
    "hyper": {15: 1.2, 16: 1.25, 17: 1.2, 18: 1.15, 19: 1.05, 20: 1.15, 21: 1.3},
    "market": {},
}


def hourly_curve(store_format: str) -> dict[int, float]:
    """Hour -> share of the day's volume (sums to 1.0) for `store_format`."""
    tilt = _FORMAT_TILT.get(store_format, {})
    weighted = {hour: w * tilt.get(hour, 1.0) for hour, w in _BASE_WEIGHTS.items()}
    total = sum(weighted.values())
    return {hour: w / total for hour, w in weighted.items()}


def distribute_daily_volume(daily_volume: float, store_format: str) -> dict[int, float]:
    """A day's forecast transaction count, spread across hours per
    `hourly_curve`. Fractional -- callers that need whole transactions
    round at display time, not here (rounding early would lose volume
    across 13 hours).
    """
    curve = hourly_curve(store_format)
    return {hour: daily_volume * share for hour, share in curve.items()}
