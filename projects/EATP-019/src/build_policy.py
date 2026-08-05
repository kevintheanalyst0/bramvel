"""Builds the SKU-store replenishment policy -- safety stock, reorder point
(= order-up-to level, see policy/formula.py), and order quantity -- for
every eligible SKU-store pair, and writes outputs/replenishment_policy.parquet,
the source bramvel_platform/transform/models/marts/inventory/
replenishment_policy.sql reads via read_parquet. Same precedent as
EATP-017/018's own mart-from-Python-output pattern: a policy computed from
a formula, not a plain SQL aggregation of `core`.

    uv run python projects/EATP-019/src/build_policy.py
"""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import polars as pl  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from src.policy import cost, demand, eligibility, formula, lead_time, service_level  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build() -> pl.DataFrame:
    con = get_duckdb_connection(read_only=True)

    log("Fetching eligible SKU-store universe (excl. Fresh Food)...")
    base = eligibility.fetch_eligible_universe(con)
    log(f"{base.height} eligible SKU-store pairs.")

    log("Deriving weekly demand mean/std from EATP-017's calibrated interval...")
    base = demand.add_weekly_demand_stats(base)

    log("Measuring empirical replenishment protection interval...")
    gaps = lead_time.fetch_gaps(con)
    base = lead_time.add_protection_interval(base, gaps)
    own_share = (base["lead_time_source"] == "own").mean()
    log(f"Protection interval measured from own history for {own_share:.1%} of series.")

    log("Fetching standard cost...")
    unit_cost = cost.fetch_unit_cost(con)
    con.close()
    base = base.join(unit_cost, on="product_key", how="left")
    # A handful of products (84 at dev scale) never had a positive on-hand
    # snapshot anywhere in the 5-year history, so cost.py's own-product
    # average is null -- fall back to the network-wide average standard
    # cost rather than leave their valuation null.
    network_avg_cost = unit_cost["standard_cost_eur"].mean()
    base = base.with_columns(pl.col("standard_cost_eur").fill_null(network_avg_cost))

    log("Applying ABC-class service level targets...")
    z_by_class = {c: service_level.z_for_abc_class(c) for c in service_level.SERVICE_LEVEL_TARGET}
    base = base.with_columns(
        pl.col("abc_class")
        .replace_strict(service_level.SERVICE_LEVEL_TARGET)
        .alias("service_level_target"),
        pl.col("abc_class").replace_strict(z_by_class).alias("service_level_z"),
    )

    log("Computing safety stock, reorder point, order quantity...")
    base = formula.add_policy(base)

    base = base.with_columns(
        (pl.col("safety_stock_units") * pl.col("standard_cost_eur")).alias(
            "safety_stock_value_eur"
        ),
        (pl.col("reorder_point_units") * pl.col("standard_cost_eur")).alias(
            "reorder_point_value_eur"
        ),
        # Recomputed from on_hand_quantity x standard_cost_eur rather than
        # trusting the mart's own on_hand_value_eur: 84 rows at dev scale
        # have a null on_hand_value_eur (a zero-quantity snapshot with no
        # own-product cost history, see the standard_cost_eur fallback
        # above) -- deriving it here keeps every row valued consistently.
        (pl.col("on_hand_quantity") * pl.col("standard_cost_eur")).alias(
            "on_hand_value_eur_derived"
        ),
        pl.lit(datetime.now(UTC)).alias("generated_at"),
    )
    return base


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = build()
    out.write_parquet(OUTPUT_DIR / "replenishment_policy.parquet")
    log(f"Wrote {out.height} rows to {OUTPUT_DIR / 'replenishment_policy.parquet'}")


if __name__ == "__main__":
    main()
