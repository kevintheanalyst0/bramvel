"""Measures product category resolution against the generator's ground
truth — `bramvel_platform/data/raw/_ground_truth/product_attribute_conflicts.
parquet`. Ground truth records every SKU ever launched with a conflict
(including delisted ones); this measures only the currently active
assortment, matching the charter's "over 95% of affected SKUs" criterion,
which is about the current catalogue, not five years of lifecycle churn.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
from eatp005_matching.product_attribute_matching import find_category_conflicts
from eatp005_survivorship.product_survivorship import resolve_category

REPO_ROOT = Path(__file__).resolve().parents[4]
RAW_ROOT = REPO_ROOT / "bramvel_platform" / "data" / "raw"
GROUND_TRUTH_PATH = RAW_ROOT / "_ground_truth" / "product_attribute_conflicts.parquet"


def current_products() -> list[dict]:
    products = pl.read_parquet(RAW_ROOT / "product" / "*.parquet")
    latest_batch = products.select(pl.col("_batch_id").max()).item()
    return products.filter(pl.col("_batch_id") == latest_batch).to_dicts()


def evaluate() -> dict:
    products = current_products()
    conflicts = find_category_conflicts(products)
    resolutions = {
        row["product_id"]: resolve_category(row["erp_category"], row["pos_category"])
        for row in conflicts
    }

    ground_truth = pl.read_parquet(GROUND_TRUTH_PATH)
    ground_truth_by_id = {
        row["product_id"]: row["true_category"] for row in ground_truth.to_dicts()
    }
    current_ids = {p["product_id"] for p in products}
    ground_truth_current = {
        pid: cat for pid, cat in ground_truth_by_id.items() if pid in current_ids
    }

    correctly_resolved = sum(
        1
        for pid, true_category in ground_truth_current.items()
        if pid in resolutions and resolutions[pid].resolved_category == true_category
    )

    return {
        "current_skus": len(products),
        "conflicts_detected": len(conflicts),
        "ground_truth_conflicts_in_current_assortment": len(ground_truth_current),
        "correctly_resolved": correctly_resolved,
        "resolution_rate": round(correctly_resolved / len(ground_truth_current), 4)
        if ground_truth_current
        else 1.0,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(evaluate(), indent=2))
