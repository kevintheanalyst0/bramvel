"""Unit tests for src/features/panel.py -- pure polars, no warehouse needed."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest
from eatp017_src.features import panel


def _weekly_dates(start: date, n: int) -> list[date]:
    return [start + timedelta(weeks=i) for i in range(n)]


def _row(product_id, store_key, week_idx, on_hand, sold, category="Grocery", store_format="hyper"):
    return {
        "product_id": product_id,
        "store_key": store_key,
        "week_start_date": date(2021, 1, 4) + timedelta(weeks=week_idx),
        "on_hand_quantity": on_hand,
        "sold_quantity": sold,
        "category": category,
        "store_format": store_format,
        "promo_line_count": 0,
        "line_count": 1,
        "iso_year": 2021,
        "iso_week": week_idx + 1,
        "subcategory_id": "GRO-001",
        "brand_name": "Acme",
        "is_private_label": False,
        "base_price_eur": 2.0,
        "country_code": "ES",
    }


def test_uncensored_week_keeps_observed_sold_quantity():
    df = pl.DataFrame([_row("P1", 1, 0, on_hand=5, sold=10)])
    out = panel.add_censoring_correction(df)
    assert out["is_censored"].to_list() == [False]
    assert out["corrected_demand"].to_list() == [10.0]


def test_censored_week_corrected_to_own_trailing_median():
    """Week 2 is censored (on_hand=0, observed sold=0). Weeks 0-1 are
    uncensored with sold_quantity 10 and 12 -- median 11. Corrected demand
    at week 2 must be max(observed=0, own trailing median=11) = 11.
    """
    rows = [
        _row("P1", 1, 0, on_hand=5, sold=10),
        _row("P1", 1, 1, on_hand=5, sold=12),
        _row("P1", 1, 2, on_hand=0, sold=0),
    ]
    df = pl.DataFrame(rows)
    out = panel.add_censoring_correction(df).sort("week_start_date")
    assert out["is_censored"].to_list() == [False, False, True]
    assert out["corrected_demand"].to_list()[-1] == pytest.approx(11.0)


def test_censored_week_never_corrects_below_observed():
    """A censored week whose observed value already exceeds the trailing
    median (a partial-week stockout that still sold well) must keep its
    own higher observed value, not be pulled down.
    """
    rows = [
        _row("P1", 1, 0, on_hand=5, sold=2),
        _row("P1", 1, 1, on_hand=5, sold=3),
        _row("P1", 1, 2, on_hand=0, sold=50),
    ]
    df = pl.DataFrame(rows)
    out = panel.add_censoring_correction(df).sort("week_start_date")
    assert out["corrected_demand"].to_list()[-1] == 50.0


def test_censored_week_with_no_own_history_falls_back_to_category_store_median():
    """P2's very first observation is censored -- no own prior history, so
    the correction must fall back to the (category, store_format) trailing
    median built from other products' history (P1), not stay at 0.
    """
    rows = [
        _row("P1", 1, 0, on_hand=5, sold=20),
        _row("P1", 1, 1, on_hand=5, sold=24),
        _row("P2", 2, 2, on_hand=0, sold=0),
    ]
    df = pl.DataFrame(rows)
    out = panel.add_censoring_correction(df)
    p2_row = out.filter(pl.col("product_id") == "P2")
    assert p2_row["corrected_demand"][0] > 0.0


def test_add_features_lag_1_never_uses_same_or_future_row():
    dates = _weekly_dates(date(2021, 1, 4), 4)
    values = [5.0, 15.0, 8.0, 22.0]
    df = pl.DataFrame(
        {
            "product_id": ["P1"] * 4,
            "store_key": [1] * 4,
            "week_start_date": dates,
            "corrected_demand": values,
            "promo_line_count": [0, 1, 0, 0],
            "line_count": [1, 1, 1, 1],
            "on_hand_quantity": [5, 5, 5, 5],
            "iso_week": [1, 2, 3, 4],
            "category": ["Grocery"] * 4,
            "base_price_eur": [2.0] * 4,
            "is_censored": [False, False, False, False],
        }
    )
    feat = panel.add_features(df, date(2021, 1, 4))
    lag_1 = feat.sort("week_start_date")["lag_1"].to_list()
    assert lag_1 == [None, 5.0, 15.0, 8.0]


def test_weeks_since_prev_obs_reflects_calendar_gap():
    """A series with a gap (week_index 0 then week_index 5) must report a
    5-week gap, not treat the two rows as adjacent observations.
    """
    df = pl.DataFrame(
        {
            "product_id": ["P1", "P1"],
            "store_key": [1, 1],
            "week_start_date": [date(2021, 1, 4), date(2021, 2, 8)],
            "corrected_demand": [10.0, 12.0],
            "promo_line_count": [0, 0],
            "line_count": [1, 1],
            "on_hand_quantity": [5, 5],
            "iso_week": [1, 6],
            "category": ["Grocery"] * 2,
            "base_price_eur": [2.0] * 2,
            "is_censored": [False, False],
        }
    )
    feat = panel.add_features(df, date(2021, 1, 4)).sort("week_start_date")
    assert feat["weeks_since_prev_obs"].to_list() == [None, 5]


@pytest.mark.parametrize(
    ("origin", "horizon", "expected_month", "expected_december"),
    [
        (date(2025, 11, 24), 3, 12, True),
        (date(2025, 7, 28), 3, 8, False),
    ],
)
def test_target_week_calendar_is_pure_date_arithmetic(
    origin, horizon, expected_month, expected_december
):
    df = pl.DataFrame({"week_start_date": [origin]})
    exprs = panel.target_week_calendar(pl.col("week_start_date"), horizon)
    out = df.with_columns(list(exprs.values()))
    assert out["target_month"][0] == expected_month
    assert out["target_is_december"][0] == expected_december
