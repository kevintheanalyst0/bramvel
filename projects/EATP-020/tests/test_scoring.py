"""Unit tests for src/promotion/scoring.py -- pure polars arithmetic, no
warehouse needed. Checks the promotional-ROI decomposition by hand."""

from __future__ import annotations

import polars as pl
from eatp020_src.promotion import scoring


def test_score_promotions_matches_a_hand_computed_example():
    lift = pl.DataFrame(
        {
            "category": ["Baby"],
            "n_promo_lines": [1000],
            "mean_qty_promo": [5.0],
            "mean_qty_nonpromo": [2.0],
            "incremental_units_per_promo_line": [3.0],
            "estimated_uplift_ratio": [2.5],
            "documented_uplift_ratio": [2.7],
        }
    )
    pullforward = pl.DataFrame(
        {"category": ["Baby"], "post_promo_coef": [0.0], "post_promo_p_value": [0.9]}
    )
    margin_inputs = pl.DataFrame(
        {
            "category": ["Baby"],
            "avg_unit_price_all": [3.5],
            "unit_price_normal": [3.5],
            "unit_cost_normal": [2.5],
            "unit_net_price_promo": [2.8],
            "unit_cost_promo": [2.5],
            "avg_weekly_net_sales_eur": [10_000.0],
        }
    )

    out = scoring.score_promotions(lift, pullforward, margin_inputs)
    row = out.row(0, named=True)

    baseline_units = 1000 * 2.0  # 2,000
    incremental_units = 1000 * 3.0  # 3,000
    unit_margin_normal = 3.5 - 2.5  # 1.0
    unit_margin_promo = 2.8 - 2.5  # 0.3
    expected_gross = incremental_units * unit_margin_promo - baseline_units * (
        unit_margin_normal - unit_margin_promo
    )

    assert row["gross_promo_margin_eur"] == expected_gross
    assert row["pullforward_cost_eur"] == 0.0  # not significant
    assert row["net_promo_margin_eur"] == expected_gross
    assert row["is_underperforming"] == (expected_gross < 0)


def test_significant_pullforward_adds_a_nonzero_cost():
    lift = pl.DataFrame(
        {
            "category": ["Baby"],
            "n_promo_lines": [1000],
            "mean_qty_promo": [5.0],
            "mean_qty_nonpromo": [2.0],
            "incremental_units_per_promo_line": [3.0],
            "estimated_uplift_ratio": [2.5],
            "documented_uplift_ratio": [2.7],
        }
    )
    pullforward = pl.DataFrame(
        {"category": ["Baby"], "post_promo_coef": [-0.5], "post_promo_p_value": [0.01]}
    )
    margin_inputs = pl.DataFrame(
        {
            "category": ["Baby"],
            "avg_unit_price_all": [3.5],
            "unit_price_normal": [3.5],
            "unit_cost_normal": [2.5],
            "unit_net_price_promo": [2.8],
            "unit_cost_promo": [2.5],
            "avg_weekly_net_sales_eur": [10_000.0],
        }
    )
    out = scoring.score_promotions(lift, pullforward, margin_inputs)
    row = out.row(0, named=True)
    assert row["pullforward_cost_eur"] > 0
    assert row["net_promo_margin_eur"] < row["gross_promo_margin_eur"]
