"""Parquet read and write helpers with the standard audit columns.

Output contract (docs/engineering/synthetic-data.md):

    bramvel_platform/data/raw/<entity>/<entity>_<yyyymm>.parquet

Every file carries `_extracted_at`, `_source_system`, `_batch_id`.
"""

from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl

from bramvel_platform.lib.dates import year_month

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_ROOT = REPO_ROOT / "bramvel_platform" / "data" / "raw"


def raw_entity_path(entity: str, period: date) -> Path:
    """Path for one entity's monthly Parquet file, per the output contract."""
    return RAW_DATA_ROOT / entity / f"{entity}_{year_month(period)}.parquet"


def write_parquet(
    df: pl.DataFrame,
    entity: str,
    period: date,
    source_system: str,
    batch_id: str,
    extracted_at: datetime | None = None,
) -> Path:
    """Write one entity's monthly extract, stamping the standard audit columns."""
    extracted_at = extracted_at or datetime.now(UTC)
    stamped = df.with_columns(
        pl.lit(extracted_at).alias("_extracted_at"),
        pl.lit(source_system).alias("_source_system"),
        pl.lit(batch_id).alias("_batch_id"),
    )
    path = raw_entity_path(entity, period)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamped.write_parquet(path)
    return path


def read_parquet(entity: str) -> pl.DataFrame:
    """Read every monthly extract for an entity, across the full history."""
    entity_dir = RAW_DATA_ROOT / entity
    if not entity_dir.is_dir() or not any(entity_dir.glob("*.parquet")):
        raise FileNotFoundError(f"No Parquet files found for entity {entity!r} in {entity_dir}")
    return pl.read_parquet(entity_dir / "*.parquet")
