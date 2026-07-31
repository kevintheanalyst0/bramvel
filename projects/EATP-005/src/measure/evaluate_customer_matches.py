"""Measures the customer matching engine against the generator's ground
truth — `bramvel_platform/data/raw/_ground_truth/customer_duplicate_pairs.
parquet`. Per the charter's notes: "Use it to measure, never to match." This
module never feeds into `build_crosswalk`; it only scores its output.

Precision/recall follow the standard record-linkage definitions:

    predicted pair   = (source_customer_id, golden_customer_id) for every
                        non-canonical row the crosswalk produced
    true pair         = (source_customer_id, canonical_customer_id) from
                        ground truth

    TP = predicted pairs that exactly match a true pair
    FP = predicted pairs with no matching true pair (wrong link, or a
         customer the crosswalk merged that was never actually a duplicate)
    FN = true pairs the crosswalk never produced (missed, or linked to the
         wrong golden id)

    precision = TP / (TP + FP)
    recall    = TP / (TP + FN)
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

REPO_ROOT = Path(__file__).resolve().parents[4]
GROUND_TRUTH_PATH = (
    REPO_ROOT
    / "bramvel_platform"
    / "data"
    / "raw"
    / "_ground_truth"
    / "customer_duplicate_pairs.parquet"
)


def load_ground_truth_pairs() -> set[tuple[str, str]]:
    df = pl.read_parquet(GROUND_TRUTH_PATH)
    return set(zip(df["source_customer_id"], df["canonical_customer_id"], strict=True))


def evaluate(crosswalk_rows: list[dict]) -> dict:
    predicted_pairs = {
        (row["source_customer_id"], row["golden_customer_id"])
        for row in crosswalk_rows
        if not row["is_canonical"]
    }
    true_pairs = load_ground_truth_pairs()

    true_positives = predicted_pairs & true_pairs
    false_positives = predicted_pairs - true_pairs
    false_negatives = true_pairs - predicted_pairs

    precision = len(true_positives) / len(predicted_pairs) if predicted_pairs else 1.0
    recall = len(true_positives) / len(true_pairs) if true_pairs else 1.0

    return {
        "true_positives": len(true_positives),
        "false_positives": len(false_positives),
        "false_negatives": len(false_negatives),
        "predicted_pairs": len(predicted_pairs),
        "ground_truth_pairs": len(true_pairs),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "false_positive_examples": sorted(false_positives)[:10],
        "false_negative_examples": sorted(false_negatives)[:10],
    }


if __name__ == "__main__":
    import json

    from eatp005_matching.customer_matching import build_crosswalk, match_customers
    from eatp005_pipeline.build_customer_mdm import current_customers

    customers = current_customers()
    crosswalk_rows = build_crosswalk(customers, match_customers(customers))
    print(json.dumps(evaluate(crosswalk_rows), indent=2))
