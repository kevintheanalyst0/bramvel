"""Unit tests for src/promotion/cannibalization.py -- pure numpy/
statsmodels, no warehouse needed."""

from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl
from eatp020_src.promotion import cannibalization


def _monthly_panel(seed: int, n_months: int = 48) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    month_index = np.arange(n_months)
    year = 2021 + month_index // 12
    month = (month_index % 12) + 1
    return pl.DataFrame(
        {
            "year": year,
            "month": month,
            "month_start_date": [date(int(y), int(m), 1) for y, m in zip(year, month, strict=True)],
            "month_index": month_index,
            "is_december": month == 12,
            "is_august": month == 8,
            "promo_share": rng.uniform(0.10, 0.18, n_months),
        }
    )


def test_estimate_cross_effect_detects_an_injected_negative_effect():
    panel_a = _monthly_panel(seed=1)
    panel_b = _monthly_panel(seed=2)
    true_cross_effect = -2.0
    log_qty_b = (
        8.0
        + 0.01 * panel_b["month_index"].to_numpy()
        + 0.5 * panel_b["promo_share"].to_numpy()
        + true_cross_effect * panel_a["promo_share"].to_numpy()
    )
    panel_b = panel_b.with_columns(pl.Series("sold_quantity", np.exp(log_qty_b)))

    result = cannibalization.estimate_cross_effect(panel_a, panel_b)
    assert result["usable"]
    assert result["cross_effect_coef"] < 0
    assert result["p_value"] < 0.05


def test_estimate_cross_effect_reports_not_usable_below_overlap_threshold():
    panel_a = _monthly_panel(seed=1, n_months=6)
    panel_b = _monthly_panel(seed=2, n_months=6).with_columns(
        pl.Series("sold_quantity", np.exp(np.full(6, 8.0)))
    )
    result = cannibalization.estimate_cross_effect(panel_a, panel_b)
    assert not result["usable"]


def test_select_pairs_picks_the_highest_revenue_subcategories():
    candidates = pl.DataFrame(
        {
            "subcategory_id": ["S1", "S1", "S2", "S2", "S3", "S3"],
            "rn": [1, 2, 1, 2, 1, 2],
            "net_sales_amount_eur": [100.0, 90.0, 500.0, 400.0, 10.0, 5.0],
        }
    )
    selected = cannibalization.select_pairs(candidates, n_pairs=2)
    assert set(selected["subcategory_id"].to_list()) == {"S1", "S2"}
