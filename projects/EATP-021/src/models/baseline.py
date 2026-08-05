"""Seasonal-naive baseline -- the benchmark every candidate model must beat.

Daily grain, weekly period: the forecast for a day `horizon` days ahead is
the actual value from the most recent day that (a) falls on the same day of
week as the target and (b) is at or before the origin -- i.e. the last
observed "same weekday" value, the standard naive forecast for data with
weekly seasonality (`docs/engineering/synthetic-data.md`: "Saturday peak ~=
1.9x Tuesday trough").

Vectorised over the whole panel via a per-row shift, same technique as
EATP-016's `add_seasonal_naive_forecasts` (52-week period there; 7-day
period here since this is daily, not weekly, grain).
"""

from __future__ import annotations

import polars as pl

WEEK_PERIOD_DAYS = 7
GROUP = ("series_type", "series_key")


def _naive_shift(horizon: int, period: int = WEEK_PERIOD_DAYS) -> int:
    """Days to look back from the origin row to reach the most recent day
    matching the target day's weekday. Always in [0, period - 1]: the target
    is `horizon` days ahead, the source is the closest multiple of `period`
    at or before it.
    """
    weeks_ahead = -(-horizon // period)  # ceil(horizon / period)
    return period * weeks_ahead - horizon


def add_seasonal_naive_forecasts(panel: pl.DataFrame, horizons: range) -> pl.DataFrame:
    """Attach one `baseline_h{h}` column per horizon to every origin row."""
    group = list(GROUP)
    df = panel.sort(["series_type", "series_key", "calendar_date"])
    exprs = [
        pl.col("volume").shift(_naive_shift(h)).over(group).alias(f"baseline_h{h}")
        for h in horizons
    ]
    return df.with_columns(exprs)


def add_actuals(panel: pl.DataFrame, horizons: range) -> pl.DataFrame:
    """Attach one `actual_h{h}` column per horizon: the real future value at
    origin + h days, used by every model's backtest evaluation.
    """
    group = list(GROUP)
    df = panel.sort(["series_type", "series_key", "calendar_date"])
    exprs = [pl.col("volume").shift(-h).over(group).alias(f"actual_h{h}") for h in horizons]
    return df.with_columns(exprs)
