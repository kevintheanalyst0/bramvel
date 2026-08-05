from __future__ import annotations

import numpy as np
import pandas as pd
from eatp018_src.rfm.segment import (
    NEVER_PURCHASED_SEGMENT,
    compute_rfm_baseline,
    rfm_segment,
    score_quintile,
    segment_summary,
)


def test_score_quintile_ranges_1_to_5():
    values = pd.Series(range(1, 101))
    scores = score_quintile(values, higher_is_better=True)
    assert scores.min() == 1
    assert scores.max() == 5
    assert scores.isin([1, 2, 3, 4, 5]).all()


def test_score_quintile_higher_is_better_true_gives_best_value_top_score():
    values = pd.Series([1, 2, 3, 4, 100])
    scores = score_quintile(values, higher_is_better=True)
    assert scores.iloc[-1] == 5
    assert scores.iloc[0] == 1


def test_score_quintile_higher_is_better_false_inverts():
    values = pd.Series(range(1, 101))  # e.g. recency_days: smaller is better
    scores = score_quintile(values, higher_is_better=False)
    # smallest value (best recency) should score highest, largest the worst
    assert scores.iloc[0] == 5
    assert scores.iloc[-1] == 1
    # and scores must be monotonically non-increasing as the value grows
    assert (scores.diff().dropna() <= 0).all()


def test_rfm_segment_covers_every_r_f_combination():
    for r in range(1, 6):
        for f in range(1, 6):
            name = rfm_segment(r, f)
            assert isinstance(name, str) and name


def test_rfm_segment_extremes():
    assert rfm_segment(5, 5) == "Champions"
    assert rfm_segment(1, 1) == "Lost"


def test_compute_rfm_baseline_separates_never_purchased():
    customer_rfm = pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D"],
            "recency_days": [5.0, 400.0, np.nan, 40.0],
            "transactions_12mo": [30, 0, 0, 5],
            "net_sales_12mo_eur": [2000.0, 0.0, 0.0, 300.0],
        }
    )
    scored = compute_rfm_baseline(customer_rfm)

    never = scored[scored["customer_id"] == "C"].iloc[0]
    assert never["rfm_segment"] == NEVER_PURCHASED_SEGMENT
    assert never["r_score"] == 0
    assert never["f_score"] == 0

    has_history = scored[scored["customer_id"] != "C"]
    assert (has_history["r_score"] > 0).all()
    assert has_history["rfm_segment"].ne(NEVER_PURCHASED_SEGMENT).all()


def test_compute_rfm_baseline_never_purchased_does_not_distort_other_scores():
    """Regression for the bug this module's own docstring documents: with
    a large tied block of "never purchased" customers folded into the same
    quintile ranking, no genuine purchaser could score R = 1. Scoring the
    two populations separately should make R = 1 reachable again for a
    real customer who is simply the most stale among purchasers.
    """
    n_never = 40
    n_real = 20
    customer_rfm = pd.DataFrame(
        {
            "customer_id": [f"N{i}" for i in range(n_never)] + [f"R{i}" for i in range(n_real)],
            "recency_days": [np.nan] * n_never + list(range(1, n_real + 1)),
            "transactions_12mo": [0] * n_never + list(range(1, n_real + 1)),
            "net_sales_12mo_eur": [0.0] * n_never + [float(i * 10) for i in range(1, n_real + 1)],
        }
    )
    scored = compute_rfm_baseline(customer_rfm)
    real = scored[scored["customer_id"].str.startswith("R")]
    assert (real["r_score"] == 1).any()


def test_segment_summary_shares_sum_to_one():
    customer_rfm = pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D"],
            "recency_days": [5.0, 400.0, 800.0, 40.0],
            "transactions_12mo": [30, 0, 0, 5],
            "net_sales_12mo_eur": [2000.0, 0.0, 0.0, 300.0],
        }
    )
    scored = compute_rfm_baseline(customer_rfm)
    summary = segment_summary(scored)
    assert abs(summary["customer_share"].sum() - 1.0) < 1e-9
