"""KMeans behavioural clustering on the feature panel (src/clustering/
features.py): purchase patterns (recency, frequency, monetary, average
order value), category affinity and channel shares.

k is selected by silhouette score across a candidate range rather than
picked by eye off an elbow curve -- roadmap/charters/EATP-018.md's
acceptance criterion requires the count to be "justified by a stated
method, not chosen arbitrarily," and silhouette gives one reportable
number per candidate k instead of a subjective knee in an inertia curve.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from .features import FeaturePanel

LOG_COLUMNS = [
    "recency_days",
    "transactions_12mo",
    "net_sales_12mo_eur",
    "avg_order_value_eur",
]

K_CANDIDATES = range(2, 11)
RANDOM_STATE = 20_250_101  # MASTER_SEED (docs/engineering/synthetic-data.md) -- reused so a re-run is byte-identical
SILHOUETTE_SAMPLE_SIZE = (
    4000  # subsample for silhouette speed; KMeans itself always fits on the full panel
)


def feature_columns(panel: FeaturePanel) -> list[str]:
    return LOG_COLUMNS + panel.share_columns


def build_feature_matrix(panel: FeaturePanel) -> pd.DataFrame:
    """Log1p on the four heavy-tailed purchase-pattern columns -- net
    sales in particular follows the generator's Pareto pattern (top 20%
    of customers = 58% of identified revenue, docs/engineering/
    synthetic-data.md), so a handful of whales would otherwise dominate
    Euclidean distance. Category/channel shares are already proportions
    in [0, 1] and need no transform.
    """
    df = panel.data
    cols = feature_columns(panel)
    x = df[cols].copy()
    for col in LOG_COLUMNS:
        x[col] = np.log1p(x[col])
    return x


@dataclass(frozen=True)
class ClusteringResult:
    scaler: StandardScaler
    model: KMeans
    feature_names: list[str]
    k: int
    silhouette_scores: dict[int, float]
    labels: np.ndarray


def select_k_and_fit(
    x: pd.DataFrame,
    k_candidates: range = K_CANDIDATES,
    random_state: int = RANDOM_STATE,
) -> ClusteringResult:
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(x)

    rng = np.random.default_rng(random_state)
    sample_idx = (
        rng.choice(len(x_scaled), size=SILHOUETTE_SAMPLE_SIZE, replace=False)
        if len(x_scaled) > SILHOUETTE_SAMPLE_SIZE
        else np.arange(len(x_scaled))
    )

    silhouette_scores: dict[int, float] = {}
    fitted: dict[int, KMeans] = {}
    for k in k_candidates:
        km = KMeans(n_clusters=k, random_state=random_state, n_init=10)
        labels = km.fit_predict(x_scaled)
        silhouette_scores[k] = float(silhouette_score(x_scaled[sample_idx], labels[sample_idx]))
        fitted[k] = km

    best_k = max(silhouette_scores, key=silhouette_scores.get)
    best_model = fitted[best_k]
    return ClusteringResult(
        scaler=scaler,
        model=best_model,
        feature_names=list(x.columns),
        k=best_k,
        silhouette_scores=silhouette_scores,
        labels=best_model.labels_,
    )


def assign_nearest_centroid(result: ClusteringResult, x: pd.DataFrame) -> np.ndarray:
    """Assigns feature rows (e.g. a different quarter's panel) to the
    nearest centroid of an already-fitted model via KMeans.predict(),
    reusing the same scaler the model was fit with. This is how
    stability.py compares segment membership across quarters without
    re-clustering each one -- which would create a label-matching problem
    across independent fits (cluster 2 in January isn't necessarily
    cluster 2 in April).
    """
    x_scaled = result.scaler.transform(x[result.feature_names])
    return result.model.predict(x_scaled)
