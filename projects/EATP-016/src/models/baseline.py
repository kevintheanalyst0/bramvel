"""Seasonal-naive baseline -- the benchmark every candidate model must beat.

Forecast for the week `horizon` weeks after `origin` = the actual value 52
weeks before that target week. Vectorised over the whole panel: since
target = origin + horizon weeks and the lookup is target - 52 weeks, the
lookup date is origin - (52 - horizon) weeks, i.e. `shift(52 - horizon)`
within each (store_key, category) group evaluated at the origin row.
"""

from __future__ import annotations

import polars as pl

SEASONAL_PERIOD_WEEKS = 52
GROUP = ("store_key", "category")


def add_seasonal_naive_forecasts(panel: pl.DataFrame, horizons: range) -> pl.DataFrame:
    """Attach one `baseline_h{h}` column per horizon to every origin row.

    Null until `52 - h` weeks of history exist for that series, same as any
    other lag feature -- the caller filters on this like it filters any
    other model's minimum-history requirement.
    """
    group = list(GROUP)
    df = panel.sort(["store_key", "category", "week_start_date"])
    exprs = [
        pl.col("net_sales_amount_eur")
        .shift(SEASONAL_PERIOD_WEEKS - h)
        .over(group)
        .alias(f"baseline_h{h}")
        for h in horizons
    ]
    return df.with_columns(exprs)


def add_actuals(panel: pl.DataFrame, horizons: range) -> pl.DataFrame:
    """Attach one `actual_h{h}` column per horizon: the real future value at
    origin + h weeks, used by every model's backtest evaluation.
    """
    group = list(GROUP)
    df = panel.sort(["store_key", "category", "week_start_date"])
    exprs = [
        pl.col("net_sales_amount_eur").shift(-h).over(group).alias(f"actual_h{h}") for h in horizons
    ]
    return df.with_columns(exprs)
