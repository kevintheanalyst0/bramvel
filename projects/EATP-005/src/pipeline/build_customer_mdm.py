"""Builds EATP-005's customer MDM outputs from the raw source-system extract
and writes them to `bramvel_platform/data/mdm/`, where the `mdm` dbt source
(`bramvel_platform/transform/models/staging/_sources.yml`) picks them up.

Python computes *which* records match and *what* the golden record's
resolved values are — an MDM-specific extraction step, the same role
`bramvel_platform/source_systems/` plays for the generator's raw data. dbt
joins this output into `core.dim_customer`; it does not compute matches or
survivorship itself (ADR-004: transformation from `stg` upward is dbt,
Python handles extraction and generation).
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
from eatp005_matching.customer_matching import build_crosswalk, match_customers
from eatp005_survivorship.customer_survivorship import resolve_marketing_consent

REPO_ROOT = Path(__file__).resolve().parents[4]
RAW_ROOT = REPO_ROOT / "bramvel_platform" / "data" / "raw"
MDM_ROOT = REPO_ROOT / "bramvel_platform" / "data" / "mdm"

_CROSSWALK_SCHEMA = {
    "source_customer_id": pl.Utf8,
    "golden_customer_id": pl.Utf8,
    "is_canonical": pl.Boolean,
    "match_method": pl.Utf8,
    "matched_on": pl.Utf8,
    "match_confidence": pl.Float64,
}
_GOLDEN_ATTRIBUTE_SCHEMA = {
    "golden_customer_id": pl.Utf8,
    "marketing_consent": pl.Boolean,
    "cluster_size": pl.Int64,
}


def current_customers() -> list[dict]:
    """The most recent monthly snapshot only — matching runs against the
    live customer master, not its full five-year history."""
    customers = pl.read_parquet(RAW_ROOT / "customer" / "*.parquet")
    latest_batch = customers.select(pl.col("_batch_id").max()).item()
    return customers.filter(pl.col("_batch_id") == latest_batch).to_dicts()


def _write(df: pl.DataFrame, table: str) -> Path:
    directory = MDM_ROOT / table
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{table}.parquet"
    df.write_parquet(path)
    return path


def build_customer_mdm() -> dict:
    """Runs matching + survivorship and writes both `mdm` source tables.
    Returns a summary used by the pipeline's own log and the README."""
    customers = current_customers()
    pairs = match_customers(customers)
    crosswalk_rows = build_crosswalk(customers, pairs)
    _write(pl.DataFrame(crosswalk_rows, schema=_CROSSWALK_SCHEMA), "customer_crosswalk")

    consent_by_id = {c["customer_id"]: c["marketing_consent"] for c in customers}
    members_by_golden: dict[str, list[str]] = {}
    for row in crosswalk_rows:
        members_by_golden.setdefault(row["golden_customer_id"], []).append(
            row["source_customer_id"]
        )

    golden_attribute_rows = [
        {
            "golden_customer_id": golden_id,
            "marketing_consent": resolve_marketing_consent(
                consent_by_id[member_id] for member_id in members
            ),
            "cluster_size": len(members),
        }
        for golden_id, members in members_by_golden.items()
    ]
    _write(
        pl.DataFrame(golden_attribute_rows, schema=_GOLDEN_ATTRIBUTE_SCHEMA),
        "customer_golden_attribute",
    )

    return {
        "customers_evaluated": len(customers),
        "pairs_found": len(pairs),
        "clusters_merged": len(members_by_golden),
        "duplicate_ids_resolved": sum(1 for r in crosswalk_rows if not r["is_canonical"]),
    }


if __name__ == "__main__":
    print(build_customer_mdm())
