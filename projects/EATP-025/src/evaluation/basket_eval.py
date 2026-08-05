"""Basket-completion evaluation for the market basket model: hide the last
line of each qualifying test-period basket, predict it from the rest, check
whether it lands in the top-k cross-sell candidates.

A different task shape from `precision_recall_at_k` (which scores a
customer-level list against everything they bought over the whole test
window) -- this one scores a single in-basket completion, which is what
`src.basket.affinity.basket_recommendations` actually answers.
"""

from __future__ import annotations

import pandas as pd

from ..basket.affinity import AffinityModel, basket_recommendations
from ..data import product_popularity

MIN_BASKET_SIZE = 2


def _qualifying_baskets(test_lines: pd.DataFrame, sample_size: int, seed: int) -> pd.Series:
    baskets = test_lines.groupby("transaction_number")["product_key"].apply(list)
    baskets = baskets[baskets.apply(len) >= MIN_BASKET_SIZE]
    if sample_size and len(baskets) > sample_size:
        baskets = baskets.sample(sample_size, random_state=seed)
    return baskets


def evaluate_basket_completion(
    model: AffinityModel,
    test_lines: pd.DataFrame,
    k: int = 5,
    sample_size: int = 5000,
    seed: int = 42,
) -> dict:
    baskets = _qualifying_baskets(test_lines, sample_size, seed)
    hits = 0
    for items in baskets:
        context, held_out = items[:-1], items[-1]
        recs = basket_recommendations(model, context, k=k)
        if not recs.empty and held_out in recs["product_key"].to_numpy():
            hits += 1
    total = len(baskets)
    return {"hit_rate_at_k": hits / total if total else 0.0, "n_baskets_evaluated": total}


def basket_popularity_baseline(
    train_lines: pd.DataFrame,
    test_lines: pd.DataFrame,
    k: int = 5,
    sample_size: int = 5000,
    seed: int = 42,
) -> dict:
    """Same task, same sample: predict the held-out item from "most popular
    product not already in the basket" instead of co-purchase affinity.
    """
    top_products = product_popularity(train_lines)["product_key"].tolist()
    baskets = _qualifying_baskets(test_lines, sample_size, seed)
    hits = 0
    for items in baskets:
        context, held_out = set(items[:-1]), items[-1]
        picks = [p for p in top_products if p not in context][:k]
        if held_out in picks:
            hits += 1
    total = len(baskets)
    return {"hit_rate_at_k": hits / total if total else 0.0, "n_baskets_evaluated": total}
