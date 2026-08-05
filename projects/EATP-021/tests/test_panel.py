"""Unit tests for src/features/panel.py -- pure polars, no warehouse needed.

Guards the acceptance criterion "no feature uses information unavailable at
forecast time": every lag/rolling feature must be computed strictly from
values at or before its own row, and target-day calendar/holiday features
must be derivable from date arithmetic (plus the holiday calendar) alone.
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
from eatp021_src.features import panel


def _daily_dates(start: date, n: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def _panel(
    series_type: str, series_key: str, series_country: str, series_attr, values: list[float]
) -> pl.DataFrame:
    dates = _daily_dates(date(2021, 1, 4), len(values))
    return pl.DataFrame(
        {
            "series_type": [series_type] * len(values),
            "series_key": [series_key] * len(values),
            "series_country": [series_country] * len(values),
            "series_attr": [series_attr] * len(values),
            "calendar_date": dates,
            "volume": values,
        }
    )


def test_add_features_lag_1_is_previous_day_same_series():
    df = _panel("store_txn", "ES_hyper", "ES", "hyper", [10.0, 20.0, 30.0, 40.0, 50.0])
    feat = panel.add_features(df, date(2021, 1, 4))
    assert feat["lag_1"].to_list() == [None, 10.0, 20.0, 30.0, 40.0]


def test_add_features_lag_never_uses_same_or_future_row():
    values = [5.0, 15.0, 8.0, 22.0, 3.0, 19.0, 7.0, 9.0]
    df = _panel("store_txn", "ES_hyper", "ES", "hyper", values)
    feat = panel.add_features(df, date(2021, 1, 4))
    lag_1 = feat["lag_1"].to_list()
    for i in range(1, len(values)):
        assert lag_1[i] == values[i - 1]


def test_add_features_does_not_mix_series():
    """Two different series must never leak into each other's lags -- the
    reason every lag/rolling expression is `.over(group)`.
    """
    dates = _daily_dates(date(2021, 1, 4), 3)
    df = pl.DataFrame(
        {
            "series_type": ["store_txn"] * 6,
            "series_key": ["ES_hyper"] * 3 + ["FR_market"] * 3,
            "series_country": ["ES"] * 3 + ["FR"] * 3,
            "series_attr": ["hyper"] * 3 + ["market"] * 3,
            "calendar_date": dates + dates,
            "volume": [10.0, 20.0, 30.0, 100.0, 200.0, 300.0],
        }
    )
    feat = panel.add_features(df, date(2021, 1, 4)).sort(["series_key", "calendar_date"])
    series1 = feat.filter(pl.col("series_key") == "ES_hyper")["lag_1"].to_list()
    series2 = feat.filter(pl.col("series_key") == "FR_market")["lag_1"].to_list()
    assert series1 == [None, 10.0, 20.0]
    assert series2 == [None, 100.0, 200.0]


def test_build_full_grid_zero_fills_missing_days():
    raw = pl.DataFrame(
        {
            "series_type": ["store_txn"],
            "series_key": ["ES_hyper"],
            "series_country": ["ES"],
            "series_attr": ["hyper"],
            "calendar_date": [date(2021, 1, 4)],
            "volume": [50.0],
        }
    )
    spine = pl.DataFrame({"calendar_date": _daily_dates(date(2021, 1, 4), 3)})
    grid = panel.build_full_grid(raw, spine)
    assert grid.shape[0] == 3
    assert grid.sort("calendar_date")["volume"].to_list() == [50.0, 0.0, 0.0]


def test_add_features_flags_known_holiday():
    # 2025-01-01 is a holiday in every country in the calendar.
    dates = _daily_dates(date(2024, 12, 30), 4)  # includes 2025-01-01
    df = pl.DataFrame(
        {
            "series_type": ["service_case"] * 4,
            "series_key": ["ES"] * 4,
            "series_country": ["ES"] * 4,
            "series_attr": [None] * 4,
            "calendar_date": dates,
            "volume": [1.0, 2.0, 3.0, 4.0],
        }
    )
    feat = panel.add_features(df, date(2020, 1, 1))
    row = feat.filter(pl.col("calendar_date") == date(2025, 1, 1))
    assert row["is_holiday"][0] is True
    other = feat.filter(pl.col("calendar_date") == date(2024, 12, 30))
    assert other["is_holiday"][0] is False


def test_add_target_day_calendar_is_pure_date_and_holiday_arithmetic():
    """Target-day calendar/holiday features must be computable from the
    origin date and the holiday calendar alone -- no dependency on a future
    row existing in any panel, which is what makes them safe to use even at
    the true forecast frontier.
    """
    df = pl.DataFrame(
        {
            "series_type": ["service_case"],
            "series_key": ["ES"],
            "series_country": ["ES"],
            "series_attr": [None],
            "calendar_date": [date(2024, 12, 20)],  # + 12 days = 2025-01-01
        }
    )
    out = panel.add_target_day_calendar(df, horizon=12)
    assert out["target_date"][0] == date(2025, 1, 1)
    assert out["target_month"][0] == 1
    assert out["target_is_holiday"][0] is True
    assert out["target_is_december"][0] is False
