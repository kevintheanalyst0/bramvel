from __future__ import annotations

import numpy as np
import polars as pl
import pytest
from eatp017_src.backtest.metrics import coverage_rate, mape, summarize, wape


def test_wape_known_values():
    actual = np.array([100.0, 200.0, 0.0])
    forecast = np.array([110.0, 180.0, 10.0])
    assert wape(actual, forecast) == pytest.approx(40 / 300)


def test_mape_ignores_zero_actuals():
    actual = np.array([0.0, 50.0])
    forecast = np.array([999.0, 55.0])
    assert abs(mape(actual, forecast) - 0.1) < 1e-9


def test_coverage_rate_all_inside():
    actual = np.array([5.0, 10.0, 15.0])
    lower = np.array([0.0, 5.0, 10.0])
    upper = np.array([10.0, 15.0, 20.0])
    assert coverage_rate(actual, lower, upper) == 1.0


def test_coverage_rate_partial():
    actual = np.array([5.0, 100.0])
    lower = np.array([0.0, 0.0])
    upper = np.array([10.0, 10.0])
    assert coverage_rate(actual, lower, upper) == 0.5


def test_summarize_splits_by_promo_and_rolls_up_all():
    results = pl.DataFrame(
        {
            "model": ["lightgbm"] * 4,
            "is_promo_week": [False, False, True, True],
            "horizon": [1, 1, 1, 1],
            "actual": [100.0, 100.0, 50.0, 50.0],
            "forecast": [110.0, 90.0, 60.0, 40.0],
        }
    )
    summary = summarize(results)
    overall = summary.filter((pl.col("is_promo_week") == "ALL") & (pl.col("horizon") == 0))
    assert overall.shape[0] == 1
    # abs_error = [10,10,10,10] sum=40; sum_actual = 100+100+50+50=300
    assert overall["wape"][0] == pytest.approx(40 / 300)

    by_promo = summary.filter((pl.col("is_promo_week") != "ALL") & (pl.col("horizon") == 0))
    assert by_promo.shape[0] == 2
