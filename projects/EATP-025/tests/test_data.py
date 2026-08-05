"""Unit tests for src/data -- the shared IndexMap and sparse-matrix
builders every method (basket, collaborative, cold-start) is built on.
"""

from __future__ import annotations

import pandas as pd
from eatp025_src.data import IndexMap, build_incidence_matrix, product_popularity

# Large surrogate key, deliberately -- see tests/test_basket.py's module docstring.
LARGE_KEY = 9_060_383_673_389_345_792


def test_index_map_round_trips_large_keys():
    index = IndexMap.from_keys([LARGE_KEY, 42])
    pos = index.key_to_pos[LARGE_KEY]
    assert int(index.pos_to_key[pos]) == LARGE_KEY


def test_index_map_deduplicates():
    index = IndexMap.from_keys([1, 1, 2, 2, 2, 3])
    assert len(index) == 3


def test_build_incidence_matrix_counts_by_default():
    df = pd.DataFrame({"a": [1, 1, 2], "b": [10, 10, 20]})
    matrix, row_index, col_index = build_incidence_matrix(df, "a", "b")
    assert matrix[row_index.key_to_pos[1], col_index.key_to_pos[10]] == 2
    assert matrix[row_index.key_to_pos[2], col_index.key_to_pos[20]] == 1


def test_build_incidence_matrix_sums_value_column():
    df = pd.DataFrame({"a": [1, 1], "b": [10, 10], "qty": [3, 4]})
    matrix, row_index, col_index = build_incidence_matrix(df, "a", "b", value_col="qty")
    assert matrix[row_index.key_to_pos[1], col_index.key_to_pos[10]] == 7


def test_product_popularity_ranks_by_distinct_customers_not_units():
    # Product 1: 1 customer buying a lot (10 units). Product 2: 3 customers,
    # fewer units each -- ranked ahead of product 1 despite fewer total units.
    df = pd.DataFrame(
        {
            "customer_key": [1, 1, 1, 2, 3, 4],
            "product_key": [100, 100, 100, 200, 200, 200],
            "sold_quantity": [10, 10, 10, 1, 1, 1],
        }
    )
    result = product_popularity(df)
    assert result.iloc[0]["product_key"] == 200
    assert result.iloc[0]["customers_reached"] == 3
