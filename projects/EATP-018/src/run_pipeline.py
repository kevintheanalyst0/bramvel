"""EATP-018 Customer Segmentation pipeline: RFM baseline, behavioural
clustering (KMeans, k selected by silhouette), stability testing across
quarters and segment profiling -- writes every output the customer_segment
mart and the dashboard read.

    uv run python projects/EATP-018/src/run_pipeline.py

Runtime at `dev` scale: well under a minute (15,000 customers, no
gradient-boosted model to fit -- unlike EATP-016/017's forecasting
pipelines).
"""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import pandas as pd  # noqa: E402
from sklearn.decomposition import PCA  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402
from src.clustering.features import active_channels, build_feature_panel  # noqa: E402
from src.clustering.model import RANDOM_STATE, build_feature_matrix, select_k_and_fit  # noqa: E402
from src.clustering.profiling import pareto_check, profile_clusters  # noqa: E402
from src.clustering.stability import assign_by_quarter, quarter_ends, stability_report  # noqa: E402
from src.rfm.segment import compute_rfm_baseline, segment_summary  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = get_duckdb_connection(read_only=True)

    log("RFM baseline (mart_customer.customer_rfm)...")
    customer_rfm = con.execute("select * from mart_customer.customer_rfm").fetchdf()
    rfm_scored = compute_rfm_baseline(customer_rfm)
    rfm_summary = segment_summary(rfm_scored)
    rfm_scored[
        [
            "customer_id",
            "customer_key",
            "recency_days",
            "transactions_12mo",
            "net_sales_12mo_eur",
            "r_score",
            "f_score",
            "m_score",
            "rfm_segment",
        ]
    ].to_csv(OUTPUT_DIR / "rfm_assignment.csv", index=False)
    rfm_summary.to_csv(OUTPUT_DIR / "rfm_segment_summary.csv", index=False)
    log(f"  {len(rfm_summary)} RFM segments.")

    log("Building behavioural feature panel (as of history_end)...")
    channels = active_channels(con)
    final_panel = build_feature_panel(con, HISTORY_END, channels=channels)
    x = build_feature_matrix(final_panel)

    log(f"Fitting KMeans on {x.shape[1]} features, selecting k by silhouette score...")
    result = select_k_and_fit(x)
    log(
        f"  chosen k={result.k}. Silhouette by k: "
        f"{ {k: round(v, 4) for k, v in result.silhouette_scores.items()} }"
    )
    pd.DataFrame(
        {
            "k": list(result.silhouette_scores.keys()),
            "silhouette_score": list(result.silhouette_scores.values()),
        }
    ).to_csv(OUTPUT_DIR / "silhouette_scores.csv", index=False)

    labeled = final_panel.data.copy()
    labeled["cluster"] = result.labels

    log("Projecting to 2D (PCA on the scaled clustering features) for the dashboard scatter...")
    x_scaled = result.scaler.transform(x[result.feature_names])
    pca = PCA(n_components=2, random_state=RANDOM_STATE)
    coords = pca.fit_transform(x_scaled)
    explained = pca.explained_variance_ratio_
    log(
        f"  PC1 {explained[0]:.1%} + PC2 {explained[1]:.1%} = {explained.sum():.1%} of variance explained."
    )
    pd.DataFrame(
        {
            "customer_id": labeled["customer_id"],
            "cluster_segment_id": labeled["cluster"],
            "pca_x": coords[:, 0],
            "pca_y": coords[:, 1],
        }
    ).to_parquet(OUTPUT_DIR / "scatter_coordinates.parquet", index=False)
    pd.DataFrame(
        {
            "component": ["PC1", "PC2"],
            "explained_variance_ratio": [float(explained[0]), float(explained[1])],
        }
    ).to_csv(OUTPUT_DIR / "pca_explained_variance.csv", index=False)

    log("Profiling segments...")
    profile = profile_clusters(labeled, final_panel.category_columns, final_panel.channel_columns)
    profile.drop(
        columns=[
            c for c in profile.columns if c.startswith(("category_share__", "channel_share__"))
        ],
        errors="ignore",
    ).to_csv(OUTPUT_DIR / "cluster_profile.csv", index=False)

    pareto = pareto_check(labeled, customer_rfm)
    pd.DataFrame([pareto]).to_csv(OUTPUT_DIR / "pareto_check.csv", index=False)
    log(
        f"  top-20% (lifetime, ever-purchased basis) hold "
        f"{pareto['lifetime_ever_purchased_top20_share']:.1%} of revenue "
        f"(documented pattern: {pareto['documented_pattern']:.0%}); "
        f"trailing-12mo/all-customers basis: {pareto['trailing_12mo_all_customers_top20_share']:.1%}."
    )

    log("Stability testing across quarters (nearest-centroid reassignment)...")
    quarters = quarter_ends(HISTORY_START, HISTORY_END)
    assignments = assign_by_quarter(con, result, channels, quarters)
    stability = stability_report(assignments)
    stability.to_csv(OUTPUT_DIR / "stability_report.csv", index=False)
    overall_stability = stability["pct_customers_unchanged"].mean()
    min_stability = stability["pct_customers_unchanged"].min()
    log(
        f"  avg unchanged across {len(stability)} consecutive quarter pairs: {overall_stability:.1%} "
        f"(min: {min_stability:.1%})."
    )

    log("Writing segment_assignment.parquet (mart source)...")
    cluster_name_by_id = dict(zip(profile["cluster"], profile["segment_name"], strict=True))
    segment_assignment = labeled[["customer_id", "customer_key", "cluster"]].copy()
    segment_assignment["cluster_segment_name"] = segment_assignment["cluster"].map(
        cluster_name_by_id
    )
    segment_assignment = segment_assignment.rename(columns={"cluster": "cluster_segment_id"})
    segment_assignment = segment_assignment.merge(
        rfm_scored[["customer_id", "rfm_segment"]], on="customer_id", how="left"
    )
    segment_assignment["as_of_date"] = HISTORY_END
    segment_assignment["generated_at"] = datetime.now(UTC)
    segment_assignment.to_parquet(OUTPUT_DIR / "segment_assignment.parquet", index=False)

    con.close()
    log("Done.")


if __name__ == "__main__":
    main()
