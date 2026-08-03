from __future__ import annotations

import numpy as np
import polars as pl
import pytest
from eatp016_src.backtest.metrics import mape, summarize, wape


def test_wape_known_values():
    actual = np.array([100.0, 200.0, 0.0])
    forecast = np.array([110.0, 180.0, 10.0])
    # sum(|error|) = 10 + 20 + 10 = 40; sum(|actual|) = 300
    assert wape(actual, forecast) == pytest.approx(40 / 300)


def test_mape_ignores_zero_actuals():
    actual = np.array([0.0, 50.0])
    forecast = np.array([999.0, 55.0])
    # Only the actual=50 row counts: |55-50|/50 = 0.1
    assert abs(mape(actual, forecast) - 0.1) < 1e-9


def test_mape_all_zero_actuals_is_nan():
    actual = np.array([0.0, 0.0])
    forecast = np.array([1.0, 2.0])
    assert np.isnan(mape(actual, forecast))


def test_wape_zero_forecast_error_is_zero():
    actual = np.array([10.0, 20.0])
    assert wape(actual, actual) == 0.0


def test_summarize_produces_all_and_per_category_rollups():
    results = pl.DataFrame(
        {
            "model": ["lightgbm", "lightgbm", "lightgbm", "lightgbm"],
            "category": ["Grocery", "Grocery", "Dairy", "Dairy"],
            "horizon": [1, 2, 1, 2],
            "actual": [100.0, 100.0, 50.0, 50.0],
            "forecast": [110.0, 90.0, 55.0, 45.0],
        }
    )
    summary = summarize(results)
    overall = summary.filter((pl.col("category") == "ALL") & (pl.col("horizon") == 0))
    assert overall.shape[0] == 1
    # Total abs error = 10+10+5+5=30, total actual = 300 -> wape = 0.1
    assert abs(overall["wape"][0] - 0.1) < 1e-9

    by_cat = summary.filter((pl.col("category") != "ALL") & (pl.col("horizon") == 0))
    assert set(by_cat["category"].to_list()) == {"Grocery", "Dairy"}
