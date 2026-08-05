"""Unit tests for the daily seasonal-naive (weekly-period) baseline -- the
benchmark every candidate model must beat (roadmap/charters/EATP-021.md
acceptance criteria).
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
from eatp021_src.models import baseline


def _daily_series(values: list[float]) -> pl.DataFrame:
    start = date(2021, 1, 4)  # a Monday
    n = len(values)
    return pl.DataFrame(
        {
            "series_type": ["store_txn"] * n,
            "series_key": ["ES_hyper"] * n,
            "calendar_date": [start + timedelta(days=i) for i in range(n)],
            "volume": values,
        }
    )


def test_naive_shift_is_always_a_lookback_in_zero_to_six_days():
    for h in range(1, 43):
        shift = baseline._naive_shift(h)
        assert 0 <= shift <= 6


def test_naive_shift_h7_is_exactly_one_week_back():
    assert baseline._naive_shift(7) == 0
    assert baseline._naive_shift(1) == 6
    assert baseline._naive_shift(8) == 6


def test_seasonal_naive_forecast_same_weekday_last_week():
    values = [float(i) for i in range(30)]
    df = _daily_series(values)
    out = baseline.add_seasonal_naive_forecasts(df, range(1, 8))
    # Origin at day index 20: baseline_h7 (exactly one week ahead) should
    # equal the origin's own value (today's value = same weekday next week).
    row = out.filter(pl.col("calendar_date") == date(2021, 1, 4) + timedelta(days=20))
    assert row["baseline_h7"][0] == values[20]
    # baseline_h1 looks back 6 days from the origin.
    assert row["baseline_h1"][0] == values[14]


def test_seasonal_naive_forecast_null_before_enough_history():
    values = [float(i) for i in range(3)]
    df = _daily_series(values)
    out = baseline.add_seasonal_naive_forecasts(df, range(1, 8))
    # baseline_h1 needs a 6-day lookback; only 3 days exist.
    assert out["baseline_h1"].null_count() == out.shape[0]


def test_add_actuals_is_future_value_at_origin_plus_horizon():
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    df = _daily_series(values)
    out = baseline.add_actuals(df, range(1, 3))
    actual_h1 = out["actual_h1"].to_list()
    assert actual_h1 == [20.0, 30.0, 40.0, 50.0, None]
