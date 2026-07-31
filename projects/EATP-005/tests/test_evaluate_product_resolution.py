import polars as pl
from eatp005_measure import evaluate_product_resolution


def test_resolution_rate_against_ground_truth(tmp_path, monkeypatch):
    raw_root = tmp_path / "raw"
    ground_truth_path = tmp_path / "ground_truth.parquet"
    monkeypatch.setattr(evaluate_product_resolution, "RAW_ROOT", raw_root)
    monkeypatch.setattr(evaluate_product_resolution, "GROUND_TRUTH_PATH", ground_truth_path)

    raw_root.joinpath("product").mkdir(parents=True)
    pl.DataFrame(
        [
            # Conflict, correctly resolved to ERP's category.
            {
                "product_id": "SKU1",
                "category": "Grocery",
                "pos_category": "Frozen",
                "_batch_id": 1,
            },
            # No conflict -- both systems agree.
            {
                "product_id": "SKU2",
                "category": "Dairy",
                "pos_category": "Dairy",
                "_batch_id": 1,
            },
            # A delisted SKU from an earlier batch -- excluded from "current".
            {
                "product_id": "SKU3",
                "category": "Bakery",
                "pos_category": "Frozen",
                "_batch_id": 0,
            },
        ]
    ).write_parquet(raw_root / "product" / "product_202512.parquet")

    pl.DataFrame(
        [
            {"product_id": "SKU1", "true_category": "Grocery"},
            {"product_id": "SKU3", "true_category": "Bakery"},
        ]
    ).write_parquet(ground_truth_path)

    result = evaluate_product_resolution.evaluate()

    assert result["current_skus"] == 2  # SKU3 dropped -- not in the latest batch
    assert result["conflicts_detected"] == 1  # only SKU1 disagrees among current SKUs
    assert result["ground_truth_conflicts_in_current_assortment"] == 1  # SKU3 excluded too
    assert result["correctly_resolved"] == 1
    assert result["resolution_rate"] == 1.0


def test_resolution_rate_is_one_when_no_ground_truth_conflicts_are_current(tmp_path, monkeypatch):
    raw_root = tmp_path / "raw"
    ground_truth_path = tmp_path / "ground_truth.parquet"
    monkeypatch.setattr(evaluate_product_resolution, "RAW_ROOT", raw_root)
    monkeypatch.setattr(evaluate_product_resolution, "GROUND_TRUTH_PATH", ground_truth_path)

    raw_root.joinpath("product").mkdir(parents=True)
    pl.DataFrame(
        [{"product_id": "SKU1", "category": "Dairy", "pos_category": "Dairy", "_batch_id": 1}]
    ).write_parquet(raw_root / "product" / "product_202512.parquet")
    pl.DataFrame([], schema={"product_id": pl.Utf8, "true_category": pl.Utf8}).write_parquet(
        ground_truth_path
    )

    result = evaluate_product_resolution.evaluate()
    assert result["resolution_rate"] == 1.0
