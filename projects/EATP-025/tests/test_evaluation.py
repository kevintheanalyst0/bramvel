"""Unit tests for src/evaluation -- precision/recall@k, coverage, diversity
and the popularity baseline, on small hand-computable fixtures.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from eatp025_src.data import IndexMap
from eatp025_src.evaluation.baseline import popularity_baseline
from eatp025_src.evaluation.metrics import (
    actual_purchases,
    catalogue_coverage,
    intra_list_diversity,
    precision_recall_at_k,
    recommendations_to_dict,
)
from scipy import sparse


def test_precision_recall_at_k_hand_computed():
    recommended = {1: [10, 11, 12], 2: [20, 21, 22]}
    actual = {
        1: {10, 99},
        2: {50},
    }  # customer 1: 1 hit of 3 recs, 1 of 2 actual; customer 2: 0 hits
    result = precision_recall_at_k(recommended, actual, k=3)
    assert result["precision_at_k"] == pytest.approx((1 / 3 + 0 / 3) / 2)
    assert result["recall_at_k"] == pytest.approx((1 / 2 + 0 / 1) / 2)
    assert result["n_customers_evaluated"] == 2


def test_precision_recall_ignores_customers_with_no_actual_purchases():
    recommended = {1: [10]}
    actual = {1: set(), 2: {5}}  # customer 1 bought nothing in the test window
    result = precision_recall_at_k(recommended, actual, k=3)
    # only customer 2 contributes -- and has no recommendation at all -> 0
    assert result["n_customers_evaluated"] == 1
    assert result["precision_at_k"] == pytest.approx(0.0)


def test_precision_recall_missing_recommendation_scores_zero_not_error():
    recommended = {}  # this customer got no recommendation at all
    actual = {1: {5}}
    result = precision_recall_at_k(recommended, actual, k=3)
    assert result["precision_at_k"] == pytest.approx(0.0)
    assert result["recall_at_k"] == pytest.approx(0.0)


def test_catalogue_coverage():
    recommended = {1: [10, 11], 2: [11, 12]}
    assert catalogue_coverage(recommended, catalogue_size=10) == pytest.approx(3 / 10)


def test_catalogue_coverage_empty_catalogue_is_zero_not_division_error():
    assert catalogue_coverage({}, catalogue_size=0) == 0.0


def test_intra_list_diversity_identical_items_is_zero():
    features = sparse.csr_matrix(np.array([[1.0, 0.0], [1.0, 0.0]]))
    index = IndexMap.from_keys([10, 11])
    recommended = {1: [10, 11]}
    assert intra_list_diversity(recommended, features, index) == pytest.approx(0.0)


def test_intra_list_diversity_orthogonal_items_is_one():
    features = sparse.csr_matrix(np.array([[1.0, 0.0], [0.0, 1.0]]))
    index = IndexMap.from_keys([10, 11])
    recommended = {1: [10, 11]}
    assert intra_list_diversity(recommended, features, index) == pytest.approx(1.0)


def test_intra_list_diversity_skips_single_item_lists():
    features = sparse.csr_matrix(np.array([[1.0, 0.0], [0.0, 1.0]]))
    index = IndexMap.from_keys([10, 11])
    recommended = {1: [10]}  # nothing to pair -- must not error, must contribute nothing
    assert intra_list_diversity(recommended, features, index) == pytest.approx(0.0)


def test_actual_purchases_groups_by_customer():
    test_lines = pd.DataFrame({"customer_key": [1, 1, 2], "product_key": [10, 11, 20]})
    result = actual_purchases(test_lines)
    assert result == {1: {10, 11}, 2: {20}}


def test_recommendations_to_dict_orders_by_rank():
    recs = pd.DataFrame(
        {"customer_key": [1, 1, 1], "rank": [2, 1, 3], "product_key": [200, 100, 300]}
    )
    result = recommendations_to_dict(recs)
    assert result == {1: [100, 200, 300]}


def test_popularity_baseline_skips_already_purchased():
    train_lines = pd.DataFrame(
        {
            "customer_key": [1, 1, 2, 3, 3, 3],
            "product_key": [10, 10, 10, 10, 11, 12],
            "sold_quantity": [1, 1, 1, 1, 1, 1],
        }
    )
    # product 10 reaches 3 customers, 11 and 12 reach 1 each -- customer 1 already has 10
    result = popularity_baseline(train_lines, customer_keys=[1], k=2)
    assert 10 not in result[1]
    assert set(result[1]) <= {11, 12}
