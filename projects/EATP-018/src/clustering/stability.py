"""Segment stability across time: does a customer keep the same cluster
from one quarter to the next? roadmap/charters/EATP-018.md's acceptance
criterion: over 80% of customers must keep their segment across
consecutive quarters.

The final model (fit once, at as_of = HISTORY_END, in model.py) is never
re-fit here. Each quarter's feature panel is scored against that model's
*existing* centroids via KMeans.predict() (model.assign_nearest_centroid)
-- re-clustering independently at every quarter would create a label-
matching problem (cluster 2 in Q1 isn't necessarily cluster 2 in Q2), and
would also be testing something different: whether re-running the whole
method gives similar groups, not whether individual customers' assigned
segment holds still over time, which is what "stable" means here.
"""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import duckdb
import pandas as pd

from .features import build_feature_panel
from .model import ClusteringResult, assign_nearest_centroid, build_feature_matrix


def quarter_ends(start: date, end: date) -> list[date]:
    return [d.date() for d in pd.date_range(start=start, end=end, freq="QE")]


def assign_by_quarter(
    con: duckdb.DuckDBPyConnection,
    result: ClusteringResult,
    channels: list[str],
    quarters: list[date],
) -> pd.DataFrame:
    """customer_id x quarter-end grid of cluster labels, index=customer_id,
    columns=quarter end dates.
    """
    columns = {}
    for q in quarters:
        panel = build_feature_panel(con, q, channels=channels)
        x = build_feature_matrix(panel)
        labels = assign_nearest_centroid(result, x)
        columns[q] = pd.Series(labels, index=panel.data["customer_id"].to_numpy())
    return pd.DataFrame(columns)


def stability_report(assignments: pd.DataFrame) -> pd.DataFrame:
    """One row per consecutive quarter pair: the % of customers whose
    cluster label is unchanged.
    """
    quarters = list(assignments.columns)
    rows = []
    for q0, q1 in pairwise(quarters):
        pct_unchanged = float((assignments[q0] == assignments[q1]).mean())
        rows.append(
            {"quarter_from": q0, "quarter_to": q1, "pct_customers_unchanged": pct_unchanged}
        )
    return pd.DataFrame(rows)
