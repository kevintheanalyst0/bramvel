"""Unit tests for src/policy/lead_time.py's fallback cascade -- pure
polars, no warehouse needed. Uses tiny synthetic gap tables to exercise
the own -> pooled -> network cascade directly, rather than depending on
the real (and much larger) dev-scale data.
"""

from __future__ import annotations

import polars as pl
from eatp019_src.policy import lead_time


def _base_df():
    return pl.DataFrame(
        {
            "product_key": [1, 2, 3],
            "store_key": [10, 20, 30],
            "category": ["Grocery", "Grocery", "Dairy"],
            "store_format": ["hyper", "hyper", "express"],
        }
    )


def test_series_with_enough_own_gaps_uses_its_own_cv():
    # product 1 / store 10 has 3 gaps of its own (4 events) -- reliable.
    gaps = pl.DataFrame(
        {
            "product_key": [1, 1, 1, 2],
            "store_key": [10, 10, 10, 20],
            "gap_days": [10, 12, 14, 100],
        }
    )
    out = lead_time.add_protection_interval(_base_df(), gaps)
    row = out.filter((pl.col("product_key") == 1) & (pl.col("store_key") == 10))
    assert row["lead_time_source"][0] == "own"
    own_mean = sum([10, 12, 14]) / 3
    own_std = pl.Series([10, 12, 14]).std()
    assert row["protection_interval_cv"][0] == own_std / own_mean


def test_series_with_too_few_own_gaps_falls_back_to_pooled():
    # product 3 / store 30 (Dairy, express) has only 1 gap of its own --
    # not reliable (MIN_OWN_GAPS=2) -- must fall back to the (Dairy,
    # express) pooled CV, computed from a *different* series in the same
    # bucket.
    df = pl.concat(
        [
            _base_df(),
            pl.DataFrame(
                {
                    "product_key": [99],
                    "store_key": [31],
                    "category": ["Dairy"],
                    "store_format": ["express"],
                }
            ),
        ]
    )
    # Give series 99 enough of its own gaps to seed the pooled bucket.
    gaps = pl.DataFrame(
        {
            "product_key": [3, 99, 99, 99],
            "store_key": [30, 31, 31, 31],
            "gap_days": [50, 6, 8, 10],
        }
    )
    out = lead_time.add_protection_interval(df, gaps)
    row = out.filter((pl.col("product_key") == 3) & (pl.col("store_key") == 30))
    assert row["lead_time_source"][0] == "category_store_format_pooled"


def test_protection_interval_mean_is_fixed_review_period():
    gaps = pl.DataFrame({"product_key": [1], "store_key": [10], "gap_days": [700]})
    out = lead_time.add_protection_interval(_base_df(), gaps)
    assert (out["protection_interval_weeks_mean"] == lead_time.REVIEW_PERIOD_WEEKS).all()
