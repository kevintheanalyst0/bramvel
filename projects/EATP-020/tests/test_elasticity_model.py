"""Unit tests for src/elasticity/model.py -- pure numpy/statsmodels, no
warehouse needed. Recovers a known elasticity from synthetic data with a
closed-form log-log relationship, the same sanity check EATP-019's own
test_formula.py ran against King's formula by hand.
"""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest
from eatp020_src.elasticity import model


def _synthetic_panel(true_beta: float, n: int = 500, seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    week_index = np.arange(n, dtype=float)
    is_december = rng.random(n) < (1 / 12)
    is_august = rng.random(n) < (1 / 12)
    promo_share = rng.uniform(0.10, 0.18, n)
    week_sin = np.sin(2 * np.pi * (week_index % 52) / 52)
    week_cos = np.cos(2 * np.pi * (week_index % 52) / 52)

    log_price = rng.normal(0, 0.05, n)  # small realistic price variation
    log_qty = (
        10.0
        + true_beta * log_price
        + 0.01 * week_index
        + 0.3 * is_december
        - 0.1 * is_august
        + 0.5 * promo_share
    )
    return pl.DataFrame(
        {
            "sold_quantity": np.exp(log_qty),
            "price_eur": np.exp(log_price),
            "week_index": week_index,
            "week_sin": week_sin,
            "week_cos": week_cos,
            "is_december": is_december,
            "is_august": is_august,
            "promo_share": promo_share,
        }
    )


_SYNTHETIC_CONTROL_COLS = [
    "week_index",
    "week_sin",
    "week_cos",
    "is_december",
    "is_august",
    "promo_share",
]


def test_fit_elasticity_recovers_a_known_negative_beta():
    df = _synthetic_panel(true_beta=-1.2)
    est = model.fit_elasticity(df, _SYNTHETIC_CONTROL_COLS)
    assert est.beta_price == pytest.approx(-1.2, abs=0.05)
    assert est.is_plausible
    assert est.note == ""


def test_fit_elasticity_flags_positive_point_estimate_with_a_note():
    df = _synthetic_panel(true_beta=0.8)
    est = model.fit_elasticity(df, _SYNTHETIC_CONTROL_COLS)
    assert est.beta_price > 0
    assert not est.is_plausible
    assert "Positive point estimate" in est.note


def test_estimate_category_elasticity_returns_one_row_per_category():
    cats = []
    for cat, beta in [("A", -1.0), ("B", -0.5)]:
        df = _synthetic_panel(true_beta=beta, seed=hash(cat) % 1000)
        df = df.with_columns(pl.lit(cat).alias("category"))
        cats.append(df)
    panel = pl.concat(cats)
    out = model.estimate_category_elasticity(panel, control_cols=_SYNTHETIC_CONTROL_COLS)
    assert set(out["category"].to_list()) == {"A", "B"}
    assert out.height == 2
