"""Unit tests for src/evaluation/basket_eval.py -- basket-completion
hit-rate, for the market basket model and its popularity baseline.
"""

from __future__ import annotations

import pandas as pd
from eatp025_src.basket.affinity import fit_affinity
from eatp025_src.evaluation.basket_eval import (
    basket_popularity_baseline,
    evaluate_basket_completion,
)

PRODUCT_A = 1_111_111_111_111_111_111
PRODUCT_B = 2_222_222_222_222_222_222
PRODUCT_C = 3_333_333_333_333_333_333


def _train_lines() -> pd.DataFrame:
    # B reaches all 8 customers, A only 5 -- B is unambiguously the more
    # popular product, so popularity ranking has no tie to break arbitrarily.
    rows = []
    for i in range(8):
        rows.append(
            {
                "transaction_number": f"T{i}",
                "product_key": PRODUCT_B,
                "customer_key": i,
                "sold_quantity": 1,
            }
        )
        if i < 5:
            rows.append(
                {
                    "transaction_number": f"T{i}",
                    "product_key": PRODUCT_A,
                    "customer_key": i,
                    "sold_quantity": 1,
                }
            )
    return pd.DataFrame(rows)


def test_basket_completion_recovers_known_pair():
    train_lines = _train_lines()
    model = fit_affinity(train_lines)
    # Test baskets: A is present, B is the held-out (last) item -- the model
    # should predict B every time, since A->B is the only pattern it knows.
    test_lines = pd.DataFrame(
        [
            {"transaction_number": "X0", "product_key": PRODUCT_A},
            {"transaction_number": "X0", "product_key": PRODUCT_B},
            {"transaction_number": "X1", "product_key": PRODUCT_A},
            {"transaction_number": "X1", "product_key": PRODUCT_B},
        ]
    )
    result = evaluate_basket_completion(model, test_lines, k=1, sample_size=10)
    assert result["hit_rate_at_k"] == 1.0
    assert result["n_baskets_evaluated"] == 2


def test_basket_completion_misses_unrelated_pair():
    train_lines = _train_lines()
    model = fit_affinity(train_lines)
    test_lines = pd.DataFrame(
        [
            {"transaction_number": "X0", "product_key": PRODUCT_A},
            {"transaction_number": "X0", "product_key": PRODUCT_C},  # C was never seen with A
        ]
    )
    result = evaluate_basket_completion(model, test_lines, k=1, sample_size=10)
    assert result["hit_rate_at_k"] == 0.0


def test_basket_popularity_baseline_recovers_most_popular_item():
    train_lines = _train_lines()
    test_lines = pd.DataFrame(
        [
            {"transaction_number": "X0", "product_key": PRODUCT_C},
            {
                "transaction_number": "X0",
                "product_key": PRODUCT_B,
            },  # B is the most popular train item
        ]
    )
    result = basket_popularity_baseline(train_lines, test_lines, k=1, sample_size=10)
    assert result["hit_rate_at_k"] == 1.0


def test_basket_completion_skips_single_line_baskets():
    train_lines = _train_lines()
    model = fit_affinity(train_lines)
    test_lines = pd.DataFrame([{"transaction_number": "solo", "product_key": PRODUCT_A}])
    result = evaluate_basket_completion(model, test_lines, k=1, sample_size=10)
    assert result["n_baskets_evaluated"] == 0
    assert result["hit_rate_at_k"] == 0.0
