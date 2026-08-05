"""Unit tests for src/collaborative -- matrix-factorization collaborative
filtering.

Synthetic fixture with two disjoint customer/product clusters (no overlap in
what either group buys) -- the real warehouse data has no such structure
(see README "Limitations"), so this proves the factorisation itself recovers
a real pattern when one exists, independent of whether the actual dataset
happens to contain one.
"""

from __future__ import annotations

import pandas as pd
import pytest
from eatp025_src.collaborative.model import fit_collaborative, recommend_top_k

# Large surrogate keys, deliberately -- see tests/test_basket.py's module docstring.
CUSTOMER_1 = 9_060_383_673_389_345_792
CUSTOMER_2 = 1_664_225_759_578_187_378
CLUSTER_A_PRODUCTS = [
    1_111_111_111_111_111_111,
    2_222_222_222_222_222_222,
    3_333_333_333_333_333_333,
]
CLUSTER_B_PRODUCTS = [
    4_444_444_444_444_444_444,
    5_555_555_555_555_555_555,
    6_666_666_666_666_666_666,
]


@pytest.fixture
def clustered_interactions() -> pd.DataFrame:
    """Two customer groups (5 customers each) that only ever buy from their
    own product cluster, repeatedly -- an unambiguous latent-factor split.
    One customer per cluster (CUSTOMER_1, CUSTOMER_2) has bought only 2 of
    their cluster's 3 products, leaving one unseen product to recommend.
    """
    rows = []
    cluster_a_customers = [CUSTOMER_1, *list(range(100, 104))]
    cluster_b_customers = [CUSTOMER_2, *list(range(200, 204))]
    for customer in cluster_a_customers:
        products = CLUSTER_A_PRODUCTS[:2] if customer == CUSTOMER_1 else CLUSTER_A_PRODUCTS
        for product in products:
            for _ in range(3):  # repeat purchases, so the interaction isn't a bare 0/1
                rows.append({"customer_key": customer, "product_key": product, "sold_quantity": 1})
    for customer in cluster_b_customers:
        products = CLUSTER_B_PRODUCTS[:2] if customer == CUSTOMER_2 else CLUSTER_B_PRODUCTS
        for product in products:
            for _ in range(3):
                rows.append({"customer_key": customer, "product_key": product, "sold_quantity": 1})
    return pd.DataFrame(rows)


def test_recommends_within_customers_own_cluster(clustered_interactions):
    model = fit_collaborative(clustered_interactions, n_components=2)
    recs = recommend_top_k(model, [CUSTOMER_1], k=1)
    assert len(recs) == 1
    recommended = int(recs["product_key"].iloc[0])
    assert recommended == CLUSTER_A_PRODUCTS[2]  # the one product CUSTOMER_1 hasn't bought yet
    assert recommended not in CLUSTER_B_PRODUCTS


def test_recommends_within_other_cluster_too(clustered_interactions):
    model = fit_collaborative(clustered_interactions, n_components=2)
    recs = recommend_top_k(model, [CUSTOMER_2], k=1)
    recommended = int(recs["product_key"].iloc[0])
    assert recommended == CLUSTER_B_PRODUCTS[2]


def test_excludes_already_purchased_products(clustered_interactions):
    model = fit_collaborative(clustered_interactions, n_components=2)
    recs = recommend_top_k(model, [CUSTOMER_1], k=10)
    recommended = set(recs["product_key"].astype(int))
    assert not recommended & {CLUSTER_A_PRODUCTS[0], CLUSTER_A_PRODUCTS[1]}


def test_unknown_customer_is_skipped_not_errored(clustered_interactions):
    model = fit_collaborative(clustered_interactions, n_components=2)
    recs = recommend_top_k(model, [999_999_999], k=5)
    assert recs.empty


def test_batching_gives_same_result_as_one_batch(clustered_interactions):
    model = fit_collaborative(clustered_interactions, n_components=2)
    customers = [CUSTOMER_1, CUSTOMER_2, 101, 201]
    one_batch = recommend_top_k(model, customers, k=1, batch_size=100)
    small_batches = recommend_top_k(model, customers, k=1, batch_size=1)
    assert set(zip(one_batch["customer_key"], one_batch["product_key"], strict=True)) == set(
        zip(small_batches["customer_key"], small_batches["product_key"], strict=True)
    )
