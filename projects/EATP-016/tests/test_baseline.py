"""Unit tests for the seasonal-naive baseline -- the benchmark every
candidate model must beat (roadmap/charters/EATP-016.md acceptance criteria).
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
from eatp016_src.models import baseline


def _weekly_series(values: list[float]) -> pl.DataFrame:
    start = date(2021, 1, 4)
    n = len(values)
    return pl.DataFrame(
        {
            "store_key": [1] * n,
            "category": ["Grocery"] * n,
            "iso_year": [2021] * n,
            "iso_week": list(range(1, n + 1)),
            "week_start_date": [start + timedelta(weeks=i) for i in range(n)],
            "net_sales_amount_eur": values,
        }
    )


def test_seasonal_naive_forecast_looks_back_52_minus_horizon_weeks():
    values = [float(i) for i in range(60)]
    df = _weekly_series(values)
    out = baseline.add_seasonal_naive_forecasts(df, range(1, 4))
    # Origin row index 55 (0-based): baseline_h1 should equal the value at
    # index 55 - (52 - 1) = 4.
    row = out.filter(pl.col("iso_week") == 56)
    assert row["baseline_h1"][0] == values[4]
    assert row["baseline_h2"][0] == values[5]
    assert row["baseline_h3"][0] == values[6]


def test_seasonal_naive_forecast_null_before_enough_history():
    values = [float(i) for i in range(10)]
    df = _weekly_series(values)
    out = baseline.add_seasonal_naive_forecasts(df, range(1, 4))
    assert out["baseline_h1"].null_count() == out.shape[0]


def test_add_actuals_is_future_value_at_origin_plus_horizon():
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    df = _weekly_series(values)
    out = baseline.add_actuals(df, range(1, 3))
    actual_h1 = out["actual_h1"].to_list()
    assert actual_h1 == [20.0, 30.0, 40.0, 50.0, None]
