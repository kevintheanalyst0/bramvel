"""Ground truth artefacts for MDM evaluation (EATP-005).

Covers the two injected defects with a well-defined correct answer:
duplicate customer records and contradictory product master data. Supplier
deduplication has no ground truth — see source_systems/README.md.
"""

from pathlib import Path

import polars as pl

from bramvel_platform.lib import io


def write_product_attribute_conflicts(df: pl.DataFrame) -> Path:
    directory = io.RAW_DATA_ROOT / "_ground_truth"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "product_attribute_conflicts.parquet"
    df.write_parquet(path)
    return path


def write_customer_duplicate_pairs(df: pl.DataFrame) -> Path:
    directory = io.RAW_DATA_ROOT / "_ground_truth"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "customer_duplicate_pairs.parquet"
    df.write_parquet(path)
    return path
