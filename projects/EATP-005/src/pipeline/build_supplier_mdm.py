"""Builds EATP-005's supplier MDM output. Same source-then-transform split
as `build_customer_mdm` — see that module's docstring for why the split
exists (ADR-004).
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
from eatp005_matching.supplier_matching import build_supplier_crosswalk, find_supplier_pairs

REPO_ROOT = Path(__file__).resolve().parents[4]
RAW_ROOT = REPO_ROOT / "bramvel_platform" / "data" / "raw"
MDM_ROOT = REPO_ROOT / "bramvel_platform" / "data" / "mdm"

_CROSSWALK_SCHEMA = {
    "source_supplier_id": pl.Utf8,
    "golden_supplier_id": pl.Utf8,
    "is_canonical": pl.Boolean,
    "match_method": pl.Utf8,
    "matched_on": pl.Utf8,
    "match_confidence": pl.Float64,
}


def current_suppliers() -> list[dict]:
    return pl.read_parquet(RAW_ROOT / "supplier" / "*.parquet").to_dicts()


def build_supplier_mdm() -> dict:
    suppliers = current_suppliers()
    pairs = find_supplier_pairs(suppliers)
    crosswalk_rows = build_supplier_crosswalk(suppliers, pairs)

    directory = MDM_ROOT / "supplier_crosswalk"
    directory.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(crosswalk_rows, schema=_CROSSWALK_SCHEMA).write_parquet(
        directory / "supplier_crosswalk.parquet"
    )

    return {
        "suppliers_evaluated": len(suppliers),
        "pairs_found": len(pairs),
        "duplicate_ids_resolved": sum(1 for r in crosswalk_rows if not r["is_canonical"]),
    }


if __name__ == "__main__":
    print(build_supplier_mdm())
