"""Popularity baseline: recommend the products reached by the most distinct
customers in training, skipping whatever a given customer already bought.

Charter acceptance criterion: "Precision@k and recall@k are reported against
a popularity baseline" -- every method in this project (basket, collaborative,
cold-start) is compared against this same baseline, computed once.
"""

from __future__ import annotations

import pandas as pd

from ..data import product_popularity


def popularity_baseline(
    train_lines: pd.DataFrame, customer_keys: list[int], k: int = 10
) -> dict[int, list[int]]:
    top_products = product_popularity(train_lines)["product_key"].tolist()
    purchased = train_lines.groupby("customer_key")["product_key"].apply(set).to_dict()

    recommendations: dict[int, list[int]] = {}
    for customer_key in customer_keys:
        seen = purchased.get(customer_key, set())
        picks: list[int] = []
        for product_key in top_products:
            if product_key in seen:
                continue
            picks.append(product_key)
            if len(picks) == k:
                break
        recommendations[customer_key] = picks
    return recommendations
