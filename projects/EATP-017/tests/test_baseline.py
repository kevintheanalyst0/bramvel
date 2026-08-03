"""Unit tests for the naive carry-forward baseline."""

from __future__ import annotations

import polars as pl
from eatp017_src.models import baseline


def test_naive_forecast_uses_lag_1_when_available():
    df = pl.DataFrame(
        {
            "lag_1": [5.0, None],
            "category_store_trailing_median_demand": [1.0, 2.0],
        }
    )
    out = baseline.add_naive_forecast(df)
    assert out["naive_forecast"][0] == 5.0


def test_naive_forecast_falls_back_to_category_store_median_when_no_own_history():
    """A series with no prior observation (lag_1 null) must use the cold-
    start fallback level, not silently forecast null/zero.
    """
    df = pl.DataFrame(
        {
            "lag_1": [None],
            "category_store_trailing_median_demand": [3.5],
        }
    )
    out = baseline.add_naive_forecast(df)
    assert out["naive_forecast"][0] == 3.5
