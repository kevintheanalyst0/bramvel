from datetime import date

import polars as pl
import pytest

from bramvel_platform.lib import io


@pytest.fixture(autouse=True)
def _raw_data_root_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(io, "RAW_DATA_ROOT", tmp_path / "raw")


def test_raw_entity_path():
    path = io.raw_entity_path("product", date(2025, 3, 15))
    assert path.name == "product_202503.parquet"
    assert path.parent.name == "product"


def test_write_parquet_stamps_audit_columns():
    df = pl.DataFrame({"product_id": [1, 2], "name": ["a", "b"]})
    path = io.write_parquet(
        df, entity="product", period=date(2025, 1, 1), source_system="erp", batch_id="batch-1"
    )

    written = pl.read_parquet(path)
    assert set(written.columns) == {
        "product_id",
        "name",
        "_extracted_at",
        "_source_system",
        "_batch_id",
    }
    assert written["_source_system"].to_list() == ["erp", "erp"]
    assert written["_batch_id"].to_list() == ["batch-1", "batch-1"]


def test_read_parquet_combines_monthly_files():
    df1 = pl.DataFrame({"customer_id": [1]})
    df2 = pl.DataFrame({"customer_id": [2]})
    io.write_parquet(df1, "customer", date(2025, 1, 1), "crm", "batch-1")
    io.write_parquet(df2, "customer", date(2025, 2, 1), "crm", "batch-2")

    result = io.read_parquet("customer")
    assert sorted(result["customer_id"].to_list()) == [1, 2]


def test_read_parquet_missing_entity_raises():
    with pytest.raises(FileNotFoundError):
        io.read_parquet("does_not_exist")
