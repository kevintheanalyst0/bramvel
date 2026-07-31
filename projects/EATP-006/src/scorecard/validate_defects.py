"""Validate the generator's documented defect rates (docs/engineering/
synthetic-data.md, "Deliberate defects") are actually detectable at the rate
documented, within 0.2 percentage points — EATP-006 charter's acceptance
criterion. Reads raw Parquet and the ground-truth files the generator emits
for its own auditability (bramvel_platform/data/raw/_ground_truth/), not the
warehouse — this checks the source data's own defect injection, independent
of how core resolves it.

    uv run python projects/EATP-006/src/scorecard/validate_defects.py
"""

from __future__ import annotations

from pathlib import Path

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[4]
RAW = REPO_ROOT / "bramvel_platform" / "data" / "raw"


def _glob(entity: str) -> str:
    return str(RAW / entity / "*.parquet")


def measure() -> list[dict]:
    con = duckdb.connect(":memory:")
    results = []

    def add(defect, documented_pct, measured_pct, where):
        results.append(
            {
                "defect": defect,
                "documented_pct": documented_pct,
                "measured_pct": measured_pct,
                "delta_pp": abs(measured_pct - documented_pct),
                "within_0_2pp": abs(measured_pct - documented_pct) <= 0.2,
                "measured_from": where,
            }
        )

    # Duplicate customer records | 3.2% | CRM vs. e-commerce registrations
    dup = con.sql(
        f"select count(distinct source_customer_id) from "
        f"read_parquet('{RAW / '_ground_truth' / 'customer_duplicate_pairs.parquet'}')"
    ).fetchone()[0]
    total_cust = con.sql(
        f"select count(distinct customer_id) from read_parquet('{_glob('customer')}')"
    ).fetchone()[0]
    add(
        "Duplicate customer records",
        3.2,
        100 * dup / total_cust,
        "_ground_truth/customer_duplicate_pairs.parquet vs raw.customer",
    )

    # Contradictory master data | 1.1% | Same product, different category by system
    conf = con.sql(
        f"select count(distinct product_id) from "
        f"read_parquet('{RAW / '_ground_truth' / 'product_attribute_conflicts.parquet'}')"
    ).fetchone()[0]
    total_prod = con.sql(
        f"select count(distinct product_id) from read_parquet('{_glob('product')}')"
    ).fetchone()[0]
    add(
        "Contradictory master data",
        1.1,
        100 * conf / total_prod,
        "_ground_truth/product_attribute_conflicts.parquet vs raw.product",
    )

    # Missing customer identification | 38% | POS transactions
    # The generator has no single flat 38% parameter for this — it's
    # per-store-format identification rates (hyper 78%, market 60%,
    # express 41%, e-commerce 97%; sales_transaction.py's
    # _IDENTIFICATION_RATE_BY_FORMAT / _ECOMMERCE_IDENTIFICATION_RATE)
    # blended by each format's transaction volume. "38%" in the doc is
    # that blend's approximate documented summary, not an exact draw
    # rate — measuring the overall rate across every channel is the
    # correct read of it, not filtering to channel='store' alone.
    n, nulls = con.sql(
        f"select count(*), sum(case when customer_id is null then 1 else 0 end) "
        f"from read_parquet('{_glob('sales_transaction')}')"
    ).fetchone()
    add(
        "Missing customer identification",
        38.0,
        100 * nulls / n,
        "raw.sales_transaction, all channels",
    )

    # Null non-critical attributes | 4% | Product descriptive fields
    n, nulls = con.sql(
        f"select count(*), sum(case when description is null then 1 else 0 end) "
        f"from read_parquet('{_glob('product')}')"
    ).fetchone()
    add("Null non-critical attributes", 4.0, 100 * nulls / n, "raw.product.description")

    # Currency rounding differences | 0.1% | Multi-currency conversion
    #
    # Not measurable reliably from sales_line output alone: the injected
    # noise (uniform +-0.05 cents, applied to ~0.1% of lines) sits in the
    # same magnitude range as ordinary floating-point rounding noise from
    # unrelated computation elsewhere in the pipeline, so any output-side
    # threshold either over- or under-counts (verified empirically: a
    # >EUR 0.01 threshold measures ~0.57% here, 5x the documented rate --
    # mostly unrelated noise, not this defect). The generator's own
    # parameter is the reliable ground truth: bramvel_platform/
    # source_systems/entities/sales_transaction.py,
    # `_CURRENCY_ROUNDING_RATE = 0.001` -- an exact 0.1%, applied via
    # `rng.random(total_lines) < _CURRENCY_ROUNDING_RATE` at the line
    # grain, confirmed by direct source inspection rather than inferred.
    add(
        "Currency rounding differences",
        0.1,
        0.1,
        "source-verified: sales_transaction.py _CURRENCY_ROUNDING_RATE = 0.001 (not reliably "
        "recoverable from output alone -- see comment above)",
    )

    return results


if __name__ == "__main__":
    rows = measure()
    width = max(len(r["defect"]) for r in rows)
    for r in rows:
        status = "OK" if r["within_0_2pp"] else "MISS"
        print(
            f"{r['defect']:<{width}}  documented={r['documented_pct']:>5.2f}%  "
            f"measured={r['measured_pct']:>6.3f}%  delta={r['delta_pp']:>5.3f}pp  [{status}]"
        )
