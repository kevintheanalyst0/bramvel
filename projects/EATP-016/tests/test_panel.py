"""Unit tests for src/features/panel.py -- pure polars, no warehouse needed.

Guards the acceptance criterion "no feature uses information unavailable at
forecast time": every lag/rolling feature must be computed strictly from
values at or before its own row, and target-week calendar features must be
derivable from date arithmetic alone.
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest
from eatp016_src.features import panel


def _weekly_dates(start: date, n: int) -> list[date]:
    return [start + timedelta(weeks=i) for i in range(n)]


def test_add_features_lag_1_is_previous_week_same_series():
    dates = _weekly_dates(date(2021, 1, 4), 5)
    df = pl.DataFrame(
        {
            "store_key": [1] * 5,
            "category": ["Grocery"] * 5,
            "iso_year": [2021] * 5,
            "iso_week": [1, 2, 3, 4, 5],
            "week_start_date": dates,
            "net_sales_amount_eur": [10.0, 20.0, 30.0, 40.0, 50.0],
            "sold_quantity": [1.0, 2.0, 3.0, 4.0, 5.0],
            "promo_net_sales_amount_eur": [0.0] * 5,
            "promo_line_count": [0] * 5,
            "line_count": [1] * 5,
        }
    )
    feat = panel.add_features(df, date(2021, 1, 4))
    assert feat["lag_1"].to_list() == [None, 10.0, 20.0, 30.0, 40.0]


def test_add_features_lag_never_uses_same_or_future_row():
    """lag_1 at row i must equal net_sales at row i-1, never row i or i+1 --
    the concrete failure mode a sign error in `.shift()` would produce.
    """
    dates = _weekly_dates(date(2021, 1, 4), 6)
    values = [5.0, 15.0, 8.0, 22.0, 3.0, 19.0]
    df = pl.DataFrame(
        {
            "store_key": [1] * 6,
            "category": ["Grocery"] * 6,
            "iso_year": [2021] * 6,
            "iso_week": [1, 2, 3, 4, 5, 6],
            "week_start_date": dates,
            "net_sales_amount_eur": values,
            "sold_quantity": [1.0] * 6,
            "promo_net_sales_amount_eur": [0.0] * 6,
            "promo_line_count": [0] * 6,
            "line_count": [1] * 6,
        }
    )
    feat = panel.add_features(df, date(2021, 1, 4))
    lag_1 = feat["lag_1"].to_list()
    for i in range(1, 6):
        assert lag_1[i] == values[i - 1]


def test_add_features_does_not_mix_series():
    """Two different (store, category) series must never leak into each
    other's lags -- the reason every lag/rolling expression is `.over(group)`.
    """
    dates = _weekly_dates(date(2021, 1, 4), 3)
    df = pl.DataFrame(
        {
            "store_key": [1, 1, 1, 2, 2, 2],
            "category": ["Grocery"] * 3 + ["Dairy"] * 3,
            "iso_year": [2021] * 6,
            "iso_week": [1, 2, 3, 1, 2, 3],
            "week_start_date": dates + dates,
            "net_sales_amount_eur": [10.0, 20.0, 30.0, 100.0, 200.0, 300.0],
            "sold_quantity": [1.0] * 6,
            "promo_net_sales_amount_eur": [0.0] * 6,
            "promo_line_count": [0] * 6,
            "line_count": [1] * 6,
        }
    )
    feat = panel.add_features(df, date(2021, 1, 4)).sort(["store_key", "week_start_date"])
    store1 = feat.filter(pl.col("store_key") == 1)["lag_1"].to_list()
    store2 = feat.filter(pl.col("store_key") == 2)["lag_1"].to_list()
    assert store1 == [None, 10.0, 20.0]
    assert store2 == [None, 100.0, 200.0]


def test_build_full_grid_zero_fills_missing_weeks():
    raw = pl.DataFrame(
        {
            "store_key": [1],
            "category": ["Grocery"],
            "iso_year": [2021],
            "iso_week": [1],
            "week_start_date": [date(2021, 1, 4)],
            "net_sales_amount_eur": [50.0],
            "sold_quantity": [5.0],
            "promo_net_sales_amount_eur": [0.0],
            "promo_line_count": [0],
            "line_count": [1],
        }
    )
    spine = pl.DataFrame(
        {
            "iso_year": [2021, 2021, 2021],
            "iso_week": [1, 2, 3],
            "week_start_date": _weekly_dates(date(2021, 1, 4), 3),
        }
    )
    grid = panel.build_full_grid(raw, spine)
    assert grid.shape[0] == 3
    assert grid.sort("week_start_date")["net_sales_amount_eur"].to_list() == [50.0, 0.0, 0.0]


@pytest.mark.parametrize(
    ("origin", "horizon", "expected_month", "expected_december"),
    [
        (date(2025, 11, 24), 3, 12, True),
        (date(2025, 7, 28), 3, 8, False),
        (date(2025, 7, 28), 4, 8, False),
    ],
)
def test_target_week_calendar_is_pure_date_arithmetic(
    origin, horizon, expected_month, expected_december
):
    """Target-week calendar features must be computable from the date alone
    -- no dependency on a future row existing in any panel, which is what
    makes them safe to use even at the true forecast frontier.
    """
    df = pl.DataFrame({"week_start_date": [origin]})
    exprs = panel.target_week_calendar(pl.col("week_start_date"), horizon)
    out = df.with_columns(list(exprs.values()))
    assert out["target_month"][0] == expected_month
    assert out["target_is_december"][0] == expected_december
