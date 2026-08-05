"""EATP-025 Intelligent Recommendations pipeline: fits the market basket,
collaborative filtering and content-based cold-start models on the temporal
training window, evaluates every method against a popularity baseline, and
writes every output the interface (`app/`) and `data/scenarios.json` were
built from.

    uv run python projects/EATP-025/src/run_pipeline.py

Runtime at `dev` scale: a few minutes (2.76M training-period sales lines,
~17,000 identified customers, ~82,000 products with training sales).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from src.basket.affinity import fit_affinity  # noqa: E402
from src.coldstart.content import (  # noqa: E402
    audience_from_neighbors,
    build_diversity_features,
    build_product_features,
    coldstart_customer_recommendations,
    nearest_products,
)
from src.collaborative import model as collaborative_model  # noqa: E402
from src.collaborative.model import recommend_top_k  # noqa: E402
from src.data import load_products, load_sales_lines, product_popularity  # noqa: E402
from src.evaluation.baseline import popularity_baseline  # noqa: E402
from src.evaluation.basket_eval import (  # noqa: E402
    basket_popularity_baseline,
    evaluate_basket_completion,
)
from src.evaluation.metrics import (  # noqa: E402
    actual_purchases,
    catalogue_coverage,
    intra_list_diversity,
    precision_recall_at_k,
    recommendations_to_dict,
)
from src.evaluation.split import TEST_END, TEST_START, TRAIN_END  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
TOP_K = 10
SAMPLE_SEED = 42


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = get_duckdb_connection(read_only=True)

    log(f"Loading training lines (<= {TRAIN_END}) and test lines ({TEST_START}..{TEST_END})...")
    train_lines = load_sales_lines(con, end=TRAIN_END)
    test_lines = load_sales_lines(con, start=TEST_START, end=TEST_END)
    products = load_products(con)
    con.close()
    log(f"  train: {len(train_lines):,} lines. test: {len(test_lines):,} lines.")

    warm_customers = set(train_lines["customer_key"].unique())
    test_customers = set(test_lines["customer_key"].unique())
    coldstart_customers = sorted(test_customers - warm_customers)
    warm_test_customers = sorted(test_customers & warm_customers)
    log(
        f"  {len(warm_test_customers)} warm customers with test purchases, "
        f"{len(coldstart_customers)} cold-start (no training history)."
    )

    warm_products = set(train_lines["product_key"].unique())
    test_products = set(test_lines["product_key"].unique())
    new_skus = sorted(test_products - warm_products)
    log(f"  {len(new_skus)} products sold in test with zero training-period sales (new SKUs).")

    # Scoped per method: an unscoped `actual` would let customers outside a
    # method's own population (e.g. cold-start customers when evaluating the
    # warm-customer collaborative model) drag its average down with 0/0 rows
    # they were never going to be recommended anything for.
    actual_all = actual_purchases(test_lines)
    actual_warm = {c: v for c, v in actual_all.items() if c in set(warm_test_customers)}
    actual_coldstart = {c: v for c, v in actual_all.items() if c in set(coldstart_customers)}

    # -- Market basket ------------------------------------------------------
    log("Fitting market basket affinity model...")
    basket_model = fit_affinity(train_lines)
    log(
        f"  {len(basket_model.product_index)} products, "
        f"{basket_model.n_transactions:,} training transactions, "
        f"{basket_model.cooccurrence.nnz:,} co-occurrence pairs above zero."
    )
    basket_result = evaluate_basket_completion(basket_model, test_lines, k=5, seed=SAMPLE_SEED)
    basket_baseline_result = basket_popularity_baseline(
        train_lines, test_lines, k=5, seed=SAMPLE_SEED
    )
    log(
        f"  basket completion hit-rate@5: {basket_result['hit_rate_at_k']:.3f} "
        f"vs popularity baseline {basket_baseline_result['hit_rate_at_k']:.3f} "
        f"({basket_result['n_baskets_evaluated']} baskets)."
    )
    pd.DataFrame(
        [
            {"method": "market_basket", **basket_result},
            {"method": "popularity_baseline", **basket_baseline_result},
        ]
    ).to_csv(OUTPUT_DIR / "eval_basket_completion.csv", index=False)

    # -- Collaborative filtering ---------------------------------------------
    log("Fitting collaborative filtering model (TruncatedSVD)...")
    cf_model = collaborative_model.fit_collaborative(train_lines)
    log(
        f"  {cf_model.user_factors.shape[0]} customers x "
        f"{cf_model.item_factors.shape[0]} products, "
        f"{cf_model.user_factors.shape[1]} components, "
        f"{cf_model.explained_variance_ratio:.1%} explained variance."
    )

    log(f"Scoring top-{TOP_K} recommendations for {len(warm_test_customers)} warm customers...")
    cf_recs = recommend_top_k(cf_model, warm_test_customers, k=TOP_K)
    cf_recs_dict = recommendations_to_dict(cf_recs)
    cf_eval = precision_recall_at_k(cf_recs_dict, actual_warm, k=TOP_K)
    baseline_recs_dict = popularity_baseline(train_lines, warm_test_customers, k=TOP_K)
    baseline_eval = precision_recall_at_k(baseline_recs_dict, actual_warm, k=TOP_K)
    log(
        f"  collaborative precision@{TOP_K}: {cf_eval['precision_at_k']:.3f}, "
        f"recall@{TOP_K}: {cf_eval['recall_at_k']:.3f} "
        f"vs baseline precision {baseline_eval['precision_at_k']:.3f}, "
        f"recall {baseline_eval['recall_at_k']:.3f} "
        f"({cf_eval['n_customers_evaluated']} customers with test purchases)."
    )
    pd.DataFrame(
        [
            {"method": "collaborative_filtering", **cf_eval},
            {"method": "popularity_baseline", **baseline_eval},
        ]
    ).to_csv(OUTPUT_DIR / "eval_personalised_vs_baseline.csv", index=False)

    # -- Coverage and diversity (collaborative, all warm customers with test activity) --
    log("Building content feature space for coverage/diversity and cold-start...")
    features, product_index = build_product_features(products)
    diversity_features, diversity_index = build_diversity_features(products)
    catalogue_size = len(products)
    cf_coverage = catalogue_coverage(cf_recs_dict, catalogue_size)
    cf_diversity = intra_list_diversity(cf_recs_dict, diversity_features, diversity_index)
    baseline_coverage = catalogue_coverage(baseline_recs_dict, catalogue_size)
    baseline_diversity = intra_list_diversity(
        baseline_recs_dict, diversity_features, diversity_index
    )
    log(
        f"  collaborative coverage: {cf_coverage:.1%}, diversity: {cf_diversity:.3f} "
        f"vs baseline coverage: {baseline_coverage:.1%}, diversity: {baseline_diversity:.3f}."
    )
    pd.DataFrame(
        [
            {
                "method": "collaborative_filtering",
                "coverage": cf_coverage,
                "diversity": cf_diversity,
            },
            {
                "method": "popularity_baseline",
                "coverage": baseline_coverage,
                "diversity": baseline_diversity,
            },
        ]
    ).to_csv(OUTPUT_DIR / "coverage_diversity.csv", index=False)

    # -- Cold-start customers -------------------------------------------------
    log(f"Evaluating cold-start fallback for {len(coldstart_customers)} customers...")
    popularity = product_popularity(train_lines)
    coldstart_recs = coldstart_customer_recommendations(popularity, products, k=TOP_K)
    coldstart_recs_dict = {c: coldstart_recs["product_key"].tolist() for c in coldstart_customers}
    coldstart_eval = precision_recall_at_k(coldstart_recs_dict, actual_coldstart, k=TOP_K)
    coldstart_baseline_dict = popularity_baseline(train_lines, coldstart_customers, k=TOP_K)
    coldstart_baseline_eval = precision_recall_at_k(
        coldstart_baseline_dict, actual_coldstart, k=TOP_K
    )
    coldstart_diversity = intra_list_diversity(
        coldstart_recs_dict, diversity_features, diversity_index
    )
    baseline_cs_diversity = intra_list_diversity(
        coldstart_baseline_dict, diversity_features, diversity_index
    )
    log(
        f"  cold-start content precision@{TOP_K}: {coldstart_eval['precision_at_k']:.3f}, "
        f"diversity: {coldstart_diversity:.3f} vs popularity baseline precision: "
        f"{coldstart_baseline_eval['precision_at_k']:.3f}, diversity: {baseline_cs_diversity:.3f} "
        f"({coldstart_eval['n_customers_evaluated']} cold-start customers with test purchases)."
    )
    pd.DataFrame(
        [
            {"method": "coldstart_content", "diversity": coldstart_diversity, **coldstart_eval},
            {
                "method": "popularity_baseline",
                "diversity": baseline_cs_diversity,
                **coldstart_baseline_eval,
            },
        ]
    ).to_csv(OUTPUT_DIR / "eval_coldstart_vs_baseline.csv", index=False)

    # -- New SKUs --------------------------------------------------------------
    log(f"Finding candidate audiences for {len(new_skus)} new SKUs (content similarity)...")
    warm_mask = np.array([key in warm_products for key in product_index.pos_to_key])
    purchasers_by_product = train_lines.groupby("product_key")["customer_key"].unique().to_dict()
    sample_new_skus = new_skus[:200] if len(new_skus) > 200 else new_skus  # bound pipeline runtime
    all_neighbors = nearest_products(
        features, product_index, sample_new_skus, candidate_mask=warm_mask, k=5
    )
    sku_rows = []
    for sku, group in all_neighbors.groupby("product_key"):
        candidates = audience_from_neighbors(group, purchasers_by_product, k_customers=TOP_K)
        # `.itertuples()`, not `.iterrows()` -- see basket_recommendations's comment;
        # same int64-customer_key/float64-affinity_score upcast risk.
        for row in candidates.itertuples(index=False):
            sku_rows.append(
                {
                    "new_product_key": sku,
                    "customer_key": row.customer_key,
                    "affinity_score": row.affinity_score,
                }
            )
    pd.DataFrame(sku_rows).to_parquet(
        OUTPUT_DIR / "new_sku_candidate_audience.parquet", index=False
    )
    log(f"  wrote candidate audiences for {len(sample_new_skus)} new SKUs.")

    # -- Sample recommendations for the interface -----------------------------
    log("Writing sample recommendation sets for the interface...")
    sample_customers = warm_test_customers[:25]
    sample_cf = cf_recs[cf_recs["customer_key"].isin(sample_customers)]
    sample_cf.to_parquet(OUTPUT_DIR / "sample_collaborative_recommendations.parquet", index=False)
    basket_model_products = pd.DataFrame({"product_key": basket_model.product_index.pos_to_key})
    basket_model_products.to_parquet(OUTPUT_DIR / "basket_model_catalogue.parquet", index=False)

    log("Done.")


if __name__ == "__main__":
    main()
