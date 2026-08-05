"""Unit tests for src/coldstart -- content-based fallback for cold-start
customers and new SKUs.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from eatp025_src.coldstart.content import (
    audience_from_neighbors,
    build_diversity_features,
    build_product_features,
    coldstart_customer_recommendations,
    nearest_products,
)

# Large surrogate keys, deliberately -- see tests/test_basket.py's module docstring.
PRODUCT_DAIRY_1 = 1_111_111_111_111_111_111
PRODUCT_DAIRY_2 = 2_222_222_222_222_222_222
PRODUCT_DAIRY_NEW = 3_333_333_333_333_333_333  # same category/brand as the two above
PRODUCT_BAKERY = 4_444_444_444_444_444_444


@pytest.fixture
def products() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "product_key": PRODUCT_DAIRY_1,
                "category": "Dairy",
                "subcategory_id": "DAI-001",
                "brand_name": "Bramvel",
                "is_private_label": True,
                "base_price_eur": 2.0,
            },
            {
                "product_key": PRODUCT_DAIRY_2,
                "category": "Dairy",
                "subcategory_id": "DAI-001",
                "brand_name": "Bramvel",
                "is_private_label": True,
                "base_price_eur": 2.1,
            },
            {
                "product_key": PRODUCT_DAIRY_NEW,
                "category": "Dairy",
                "subcategory_id": "DAI-001",
                "brand_name": "Bramvel",
                "is_private_label": True,
                "base_price_eur": 2.2,
            },
            {
                "product_key": PRODUCT_BAKERY,
                "category": "Bakery",
                "subcategory_id": "BAK-001",
                "brand_name": "OtherBrand",
                "is_private_label": False,
                "base_price_eur": 3.0,
            },
        ]
    )


def test_nearest_products_finds_same_category(products):
    features, product_index = build_product_features(products)
    result = nearest_products(features, product_index, [PRODUCT_DAIRY_NEW], k=1)
    assert len(result) == 1
    neighbor = int(result["neighbor_product_key"].iloc[0])
    assert neighbor in (PRODUCT_DAIRY_1, PRODUCT_DAIRY_2)
    assert result["similarity"].iloc[0] > 0.5


def test_diversity_features_ignore_brand(products):
    """Two Dairy products share subcategory + category regardless of brand
    -- the diversity feature space must not include brand (see
    `build_diversity_features`'s docstring: brand is near-one-hot-per-SKU
    and swamps the category signal).
    """
    features, product_index = build_diversity_features(products)
    dairy_pos = [
        product_index.key_to_pos[PRODUCT_DAIRY_1],
        product_index.key_to_pos[PRODUCT_DAIRY_2],
    ]
    row_a, row_b = features[dairy_pos[0]].toarray(), features[dairy_pos[1]].toarray()
    assert np.array_equal(row_a, row_b)  # identical category+subcategory -> identical feature row


def test_candidate_mask_excludes_products(products):
    features, product_index = build_product_features(products)
    warm_mask = np.array([key != PRODUCT_DAIRY_1 for key in product_index.pos_to_key])
    result = nearest_products(
        features, product_index, [PRODUCT_DAIRY_NEW], candidate_mask=warm_mask, k=5
    )
    assert PRODUCT_DAIRY_1 not in result["neighbor_product_key"].to_numpy()


def test_coldstart_customer_recommendations_diversifies_by_category():
    popularity = pd.DataFrame(
        {
            "product_key": [PRODUCT_DAIRY_1, PRODUCT_DAIRY_2, PRODUCT_BAKERY],
            "customers_reached": [50, 40, 45],
            "units": [100, 90, 95],
        }
    )
    products_df = pd.DataFrame(
        [
            {"product_key": PRODUCT_DAIRY_1, "category": "Dairy"},
            {"product_key": PRODUCT_DAIRY_2, "category": "Dairy"},
            {"product_key": PRODUCT_BAKERY, "category": "Bakery"},
        ]
    )
    result = coldstart_customer_recommendations(popularity, products_df, k=2)
    # Round-robin by category: the most-reached Dairy product (50) and the
    # most-reached Bakery product (45) come before the second Dairy product (40).
    assert list(result["product_key"]) == [PRODUCT_DAIRY_1, PRODUCT_BAKERY]


def test_audience_from_neighbors_weights_by_similarity_and_sums_across_neighbours():
    neighbors = pd.DataFrame(
        [
            {
                "product_key": PRODUCT_DAIRY_NEW,
                "neighbor_product_key": PRODUCT_DAIRY_1,
                "similarity": 0.9,
            },
            {
                "product_key": PRODUCT_DAIRY_NEW,
                "neighbor_product_key": PRODUCT_DAIRY_2,
                "similarity": 0.5,
            },
        ]
    )
    purchasers = {
        PRODUCT_DAIRY_1: np.array([111, 222]),
        PRODUCT_DAIRY_2: np.array([222, 333]),
    }
    result = audience_from_neighbors(neighbors, purchasers, k_customers=10)
    scores = dict(zip(result["customer_key"], result["affinity_score"], strict=True))
    assert scores[111] == pytest.approx(0.9)
    assert scores[333] == pytest.approx(0.5)
    assert scores[222] == pytest.approx(1.4)  # bought both neighbours -- similarities sum
