from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from eatp018_src.clustering.features import FeaturePanel
from eatp018_src.clustering.model import (
    assign_nearest_centroid,
    build_feature_matrix,
    select_k_and_fit,
)


def _synthetic_panel(n_per_blob: int = 60, seed: int = 1) -> FeaturePanel:
    """Three well-separated synthetic blobs (recency/frequency/monetary),
    with one category and one channel column each fixed at a constant
    share -- enough structure for KMeans to recover exactly 3 clusters
    without needing the real warehouse.
    """
    rng = np.random.default_rng(seed)
    blobs = []
    for i, (recency, freq, monetary) in enumerate([(5, 40, 3000), (60, 10, 500), (400, 1, 20)]):
        blobs.append(
            pd.DataFrame(
                {
                    "customer_id": [f"C{i}_{j}" for j in range(n_per_blob)],
                    "customer_key": range(i * n_per_blob, (i + 1) * n_per_blob),
                    "recency_days": recency + rng.normal(0, 1, n_per_blob).clip(-2, 2),
                    "transactions_12mo": np.maximum(0, freq + rng.normal(0, 1, n_per_blob)),
                    "net_sales_12mo_eur": np.maximum(0, monetary + rng.normal(0, 20, n_per_blob)),
                    "avg_order_value_eur": monetary / max(freq, 1) + rng.normal(0, 1, n_per_blob),
                    "category_share__A": 1.0,
                    "channel_share__Store": 1.0,
                }
            )
        )
    data = pd.concat(blobs, ignore_index=True)
    return FeaturePanel(
        data=data,
        category_columns=["category_share__A"],
        channel_columns=["channel_share__Store"],
        as_of=date(2025, 12, 31),
    )


def test_build_feature_matrix_log_transforms_only_the_named_columns():
    panel = _synthetic_panel()
    x = build_feature_matrix(panel)
    expected = np.log1p(panel.data["net_sales_12mo_eur"])
    assert np.allclose(x["net_sales_12mo_eur"], expected)
    # share columns pass through untouched
    assert (x["category_share__A"] == 1.0).all()


def test_select_k_and_fit_recovers_three_well_separated_blobs():
    panel = _synthetic_panel()
    x = build_feature_matrix(panel)
    result = select_k_and_fit(x, k_candidates=range(2, 6))
    assert result.k == 3
    assert len(np.unique(result.labels)) == 3


def test_select_k_and_fit_is_deterministic():
    panel = _synthetic_panel()
    x = build_feature_matrix(panel)
    r1 = select_k_and_fit(x, k_candidates=range(2, 6))
    r2 = select_k_and_fit(x, k_candidates=range(2, 6))
    assert r1.k == r2.k
    assert (r1.labels == r2.labels).all()


def test_assign_nearest_centroid_matches_original_labels_on_same_data():
    panel = _synthetic_panel()
    x = build_feature_matrix(panel)
    result = select_k_and_fit(x, k_candidates=range(2, 6))
    reassigned = assign_nearest_centroid(result, x)
    assert (reassigned == result.labels).all()
