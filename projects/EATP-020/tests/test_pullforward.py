"""Unit tests for src/promotion/pullforward.py -- pure numpy/statsmodels,
no warehouse needed."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
from eatp020_src.promotion import pullforward


def _weekly_panel(pull_forward_strength: float, n_weeks: int = 260, seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    week_index = np.arange(n_weeks, dtype=float)
    month = (week_index.astype(int) % 12) + 1
    is_december = month == 12
    is_august = month == 8
    week_sin = np.sin(2 * np.pi * (week_index % 52) / 52)
    week_cos = np.cos(2 * np.pi * (week_index % 52) / 52)
    promo_share = rng.uniform(0.10, 0.18, n_weeks)

    baseline_log_qty = 10.0 + 0.001 * week_index + 0.3 * is_december - 0.1 * is_august
    shock = 0.5 * (promo_share - promo_share.mean())
    log_qty = baseline_log_qty + shock

    # Pull-forward: next week's demand dips in proportion to this week's
    # promo shock, strength controlled by pull_forward_strength.
    log_qty[1:] -= pull_forward_strength * shock[:-1]

    start = date(2021, 1, 4)
    week_start_date = [start + timedelta(weeks=int(w)) for w in week_index]

    return pl.DataFrame(
        {
            "category": ["Baby"] * n_weeks,
            "week_start_date": week_start_date,
            "sold_quantity": np.exp(log_qty),
            "week_index": week_index,
            "week_sin": week_sin,
            "week_cos": week_cos,
            "is_december": is_december,
            "is_august": is_august,
            "promo_share": promo_share,
        }
    )


def test_no_pullforward_gives_a_small_post_promo_coefficient():
    panel = _weekly_panel(pull_forward_strength=0.0)
    out = pullforward.estimate_pullforward(panel)
    row = out.row(0, named=True)
    assert abs(row["post_promo_coef"]) < 0.5


def test_injected_pullforward_is_detected_as_a_negative_post_promo_coefficient():
    panel = _weekly_panel(pull_forward_strength=1.0, n_weeks=520)
    out = pullforward.estimate_pullforward(panel)
    row = out.row(0, named=True)
    assert row["post_promo_coef"] < 0
    assert row["post_promo_p_value"] < 0.05


def test_output_has_one_row_per_category():
    a = _weekly_panel(0.0, seed=1).with_columns(pl.lit("A").alias("category"))
    b = _weekly_panel(0.0, seed=2).with_columns(pl.lit("B").alias("category"))
    out = pullforward.estimate_pullforward(pl.concat([a, b]))
    assert set(out["category"].to_list()) == {"A", "B"}
