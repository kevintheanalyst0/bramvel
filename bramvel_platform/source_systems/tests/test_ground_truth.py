import polars as pl
import pytest

from bramvel_platform.lib import io
from bramvel_platform.source_systems import ground_truth


@pytest.fixture(autouse=True)
def _raw_data_root_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(io, "RAW_DATA_ROOT", tmp_path / "raw")


def test_write_product_attribute_conflicts():
    df = pl.DataFrame(
        {
            "product_id": ["SKU0000001"],
            "source_system": ["pos"],
            "true_category": ["Grocery"],
            "observed_category": ["Frozen"],
        }
    )
    path = ground_truth.write_product_attribute_conflicts(df)

    assert path == io.RAW_DATA_ROOT / "_ground_truth" / "product_attribute_conflicts.parquet"
    assert path.exists()
    assert pl.read_parquet(path).equals(df)
