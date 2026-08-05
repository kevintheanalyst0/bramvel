"""Offline evaluation metrics -- charter acceptance criteria: Precision@k /
Recall@k against the popularity baseline, plus "catalogue coverage and
recommendation diversity ... not just accuracy."

These are this project's own model-evaluation metrics (like EATP-016..021's
MAPE, silhouette score, stability report), not enterprise KPIs -- they do not
belong in `docs/catalogs/kpi-catalog.md`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.metrics.pairwise import cosine_similarity

from ..data import IndexMap


def precision_recall_at_k(
    recommended: dict[int, list[int]], actual: dict[int, set[int]], k: int
) -> dict:
    """Average Precision@k / Recall@k over customers who bought something in
    the test window (an empty `actual` set contributes nothing to either
    metric's average -- there is no "recall" definable for someone who
    bought nothing).
    """
    precisions, recalls = [], []
    for customer_key, actual_items in actual.items():
        if not actual_items:
            continue
        recs = recommended.get(customer_key, [])[:k]
        hits = len(set(recs) & actual_items)
        precisions.append(hits / len(recs) if recs else 0.0)
        recalls.append(hits / len(actual_items))
    return {
        "precision_at_k": float(np.mean(precisions)) if precisions else 0.0,
        "recall_at_k": float(np.mean(recalls)) if recalls else 0.0,
        "n_customers_evaluated": len(precisions),
    }


def catalogue_coverage(recommended: dict[int, list[int]], catalogue_size: int) -> float:
    """Share of the catalogue that appears in at least one customer's list --
    a model that always recommends the same 10 bestsellers scores near zero
    here even with strong precision.
    """
    all_recommended: set[int] = set()
    for items in recommended.values():
        all_recommended.update(items)
    return len(all_recommended) / catalogue_size if catalogue_size else 0.0


def intra_list_diversity(
    recommended: dict[int, list[int]], features: sparse.csr_matrix, product_index: IndexMap
) -> float:
    """1 - the average pairwise content-cosine-similarity within each
    customer's own list, averaged over customers with >= 2 recommendations.
    Low diversity means a customer's list is ten near-identical products.
    """
    scores = []
    for items in recommended.values():
        positions = [product_index.key_to_pos[i] for i in items if i in product_index.key_to_pos]
        if len(positions) < 2:
            continue
        similarity = cosine_similarity(features[positions])
        upper = np.triu_indices(len(positions), k=1)
        scores.append(1.0 - similarity[upper].mean())
    return float(np.mean(scores)) if scores else 0.0


def actual_purchases(test_lines: pd.DataFrame) -> dict[int, set[int]]:
    """customer_key -> set of product_key bought in the test window."""
    return test_lines.groupby("customer_key")["product_key"].apply(set).to_dict()


def recommendations_to_dict(recommendations: pd.DataFrame) -> dict[int, list[int]]:
    """A `recommend_top_k`-shaped DataFrame (customer_key, rank, product_key,
    ...) to the `{customer_key: [product_key, ...]}` shape every metric
    function above expects.
    """
    ordered = recommendations.sort_values(["customer_key", "rank"])
    return ordered.groupby("customer_key")["product_key"].apply(list).to_dict()
