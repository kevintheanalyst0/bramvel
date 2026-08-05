"""Builds promotional lift, pull-forward, cannibalisation and
underperforming-promotion scoring, writing:

    outputs/promotional_lift.parquet
    outputs/pullforward.parquet
    outputs/cannibalization_pairs.parquet
    outputs/promotion_scoring.parquet

    uv run python projects/EATP-020/src/build_promotion.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import polars as pl

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from src.elasticity import panel  # noqa: E402
from src.promotion import cannibalization, lift, pullforward, scoring  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
N_SUBSTITUTE_PAIRS = 4


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_lift_and_pullforward(con) -> tuple:
    log("Fetching line-level sales for promotional lift...")
    line_level = lift.fetch_line_level(con)
    lift_df = lift.estimate_promotional_lift(line_level)
    log("Promotional lift estimated for all 12 categories.")

    log("Fetching category-week panel for pull-forward test...")
    category_week_panel = panel.add_category_week_features(panel.fetch_category_week_panel(con))
    pullforward_df = pullforward.estimate_pullforward(category_week_panel)
    log("Pull-forward test estimated for all 12 categories.")
    return lift_df, pullforward_df


def build_cannibalization(con) -> pl.DataFrame:
    log("Selecting substitute product pairs...")
    candidates = cannibalization.fetch_substitute_pair_candidates(con)
    pairs = cannibalization.select_pairs(candidates, N_SUBSTITUTE_PAIRS)
    log(f"{pairs['subcategory_id'].n_unique()} substitute pairs selected.")

    product_keys = pairs["product_key"].to_list()
    sku_panel = panel.add_sku_month_features(panel.fetch_sku_month_panel(con, product_keys))

    rows = []
    for subcat in pairs["subcategory_id"].unique().to_list():
        pair = pairs.filter(pl.col("subcategory_id") == subcat).sort("rn")
        product_a = pair.row(0, named=True)
        product_b = pair.row(1, named=True)
        panel_a = sku_panel.filter(pl.col("product_key") == product_a["product_key"])
        panel_b = sku_panel.filter(pl.col("product_key") == product_b["product_key"])
        result = cannibalization.estimate_cross_effect(panel_a, panel_b)
        rows.append(
            {
                "subcategory_id": subcat,
                "category": product_a["category"],
                "product_a_id": product_a["product_id"],
                "product_a_name": product_a["product_name"],
                "product_b_id": product_b["product_id"],
                "product_b_name": product_b["product_name"],
                **result,
            }
        )
    return pl.DataFrame(rows)


def build() -> None:
    con = get_duckdb_connection(read_only=True)

    lift_df, pullforward_df = build_lift_and_pullforward(con)
    cannibalization_df = build_cannibalization(con)

    log("Fetching category margin inputs for promotion scoring...")
    margin_inputs = scoring.fetch_category_margin_inputs(con)
    con.close()

    log("Scoring promotional performance per category...")
    scoring_df = scoring.score_promotions(lift_df, pullforward_df, margin_inputs)
    log(f"{int(scoring_df['is_underperforming'].sum())}/12 categories flagged underperforming.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    lift_df.write_parquet(OUTPUT_DIR / "promotional_lift.parquet")
    pullforward_df.write_parquet(OUTPUT_DIR / "pullforward.parquet")
    cannibalization_df.write_parquet(OUTPUT_DIR / "cannibalization_pairs.parquet")
    scoring_df.write_parquet(OUTPUT_DIR / "promotion_scoring.parquet")
    log(f"Wrote outputs to {OUTPUT_DIR}")


if __name__ == "__main__":
    build()
