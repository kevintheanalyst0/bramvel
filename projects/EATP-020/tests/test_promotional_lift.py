"""Unit tests for src/promotion/lift.py -- pure numpy/scipy, no warehouse
needed."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest
from eatp020_src.promotion import lift


def test_generator_documented_uplift_spans_the_documented_range():
    documented = lift.generator_documented_uplift()
    assert len(documented) == 12
    assert min(documented.values()) == 1.4
    assert max(documented.values()) == 3.2


def test_estimate_promotional_lift_recovers_a_known_uplift_ratio():
    rng = np.random.default_rng(0)
    n = 20_000
    nonpromo_mean, uplift = 3.0, 1.5
    nonpromo_qty = rng.poisson(nonpromo_mean, n).astype(float)
    promo_qty = rng.poisson(nonpromo_mean * uplift, n).astype(float)

    df = pl.concat(
        [
            pl.DataFrame(
                {
                    "category": ["Baby"] * n,
                    "is_promotional": [False] * n,
                    "sold_quantity": nonpromo_qty,
                }
            ),
            pl.DataFrame(
                {"category": ["Baby"] * n, "is_promotional": [True] * n, "sold_quantity": promo_qty}
            ),
        ]
    )
    out = lift.estimate_promotional_lift(df)
    row = out.filter(pl.col("category") == "Baby").row(0, named=True)
    assert row["estimated_uplift_ratio"] == pytest.approx(1.5, rel=0.1)
    assert row["p_value"] < 0.05
