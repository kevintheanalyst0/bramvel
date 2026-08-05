"""Backtests the replenishment policy formula against historical demand
across a grid of target service levels, producing the service-level-vs-
inventory-value trade-off curve the charter's acceptance criteria require
("presented as a curve, not a single recommended point").

Runs on a stratified sample of SKU-store series (per ABC class), not the
full ~24k-row eligible population: this project also delivers the
production policy for every eligible series (build_policy.py) at one
target service level each; this script's job is only to show *how* the
achieved service level and inventory cost trade off as the target moves,
which a representative sample answers just as well as the full
population, at a fraction of the runtime.

    uv run python projects/EATP-019/src/simulation/run_simulation.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import numpy as np  # noqa: E402
import polars as pl  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START, MASTER_SEED  # noqa: E402
from src.policy import service_level  # noqa: E402
from src.simulation import engine  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
SAMPLE_PER_CLASS = 150
CSL_GRID = (0.80, 0.85, 0.90, 0.925, 0.95, 0.97, 0.98, 0.99)

_WEEKLY_DEMAND_QUERY = """
    with week_spine as (
        select iso_year, iso_week, min(calendar_date) as week_start_date
        from core.dim_date
        where calendar_date between ? and ?
        group by 1, 2
    ),
    sales as (
        select f.product_key, f.store_key, d.iso_year, d.iso_week,
            sum(f.sold_quantity) as sold_quantity
        from core.fact_sales_line f
        inner join core.dim_date d on f.date_key = d.date_key
        inner join sample_pairs sp
            on f.product_key = sp.product_key and f.store_key = sp.store_key
        where f.store_key > 0
        group by 1, 2, 3, 4
    )
    select
        sp.product_key,
        sp.store_key,
        ws.week_start_date,
        coalesce(s.sold_quantity, 0.0) as sold_quantity
    from sample_pairs sp
    cross join week_spine ws
    left join sales s
        on sp.product_key = s.product_key and sp.store_key = s.store_key
        and ws.iso_year = s.iso_year and ws.iso_week = s.iso_week
    order by sp.product_key, sp.store_key, ws.week_start_date
"""


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def stratified_sample(policy: pl.DataFrame, n_per_class: int, seed: int) -> pl.DataFrame:
    parts = []
    for abc_class in sorted(policy["abc_class"].unique()):
        pool = policy.filter(pl.col("abc_class") == abc_class)
        n = min(n_per_class, pool.height)
        parts.append(pool.sample(n=n, seed=seed, shuffle=True))
    return pl.concat(parts)


def fetch_weekly_demand(con, sample: pl.DataFrame) -> pl.DataFrame:
    con.register("sample_pairs", sample.select(["product_key", "store_key"]))
    demand = con.execute(_WEEKLY_DEMAND_QUERY, [HISTORY_START, HISTORY_END]).pl()
    con.unregister("sample_pairs")
    return demand


def run_curve(sample: pl.DataFrame, demand: pl.DataFrame) -> pl.DataFrame:
    demand_by_series = {
        (pk, sk): g.sort("week_start_date")["sold_quantity"].to_numpy()
        for (pk, sk), g in demand.group_by(["product_key", "store_key"])
    }

    rows = []
    for series in sample.iter_rows(named=True):
        key = (series["product_key"], series["store_key"])
        weekly_demand = demand_by_series.get(key)
        if weekly_demand is None or len(weekly_demand) == 0:
            continue
        d = series["weekly_demand_mean_units"]
        sigma_d = series["weekly_demand_std_units"]
        ell = series["protection_interval_weeks_mean"]
        sigma_l = series["protection_interval_weeks_std"]
        unit_cost = series["standard_cost_eur"]

        for csl in CSL_GRID:
            z = service_level.z_for_service_level(csl)
            safety_stock = z * np.sqrt(ell * sigma_d**2 + d**2 * sigma_l**2)
            order_up_to = d * ell + safety_stock
            result = engine.simulate(weekly_demand, review_weeks=ell, order_up_to_level=order_up_to)
            rows.append(
                {
                    "product_key": series["product_key"],
                    "store_key": series["store_key"],
                    "abc_class": series["abc_class"],
                    "csl_target": csl,
                    "achieved_service_level": result.achieved_service_level,
                    "avg_inventory_units": result.avg_on_hand_units,
                    "avg_inventory_value_eur": result.avg_on_hand_units * unit_cost,
                }
            )
    return pl.DataFrame(rows)


def summarize(per_series: pl.DataFrame) -> pl.DataFrame:
    overall = per_series.group_by("csl_target").agg(
        pl.lit("ALL").alias("abc_class"),
        pl.len().alias("n_series"),
        pl.col("achieved_service_level").mean(),
        pl.col("avg_inventory_units").mean(),
        pl.col("avg_inventory_value_eur").mean(),
    )
    by_class = per_series.group_by(["csl_target", "abc_class"]).agg(
        pl.len().alias("n_series"),
        pl.col("achieved_service_level").mean(),
        pl.col("avg_inventory_units").mean(),
        pl.col("avg_inventory_value_eur").mean(),
    )
    return pl.concat([overall, by_class.select(overall.columns)]).sort(["abc_class", "csl_target"])


def main() -> None:
    con = get_duckdb_connection(read_only=True)

    log("Loading production policy output...")
    policy = pl.read_parquet(PROJECT_DIR / "outputs" / "replenishment_policy.parquet")

    log(f"Sampling up to {SAMPLE_PER_CLASS} series per ABC class...")
    sample = stratified_sample(policy, SAMPLE_PER_CLASS, MASTER_SEED)
    log(f"Sampled {sample.height} series.")

    log("Fetching historical weekly demand for the sample...")
    demand = fetch_weekly_demand(con, sample)
    con.close()

    log(f"Simulating {len(CSL_GRID)} target service levels per series...")
    per_series = run_curve(sample, demand)

    log("Aggregating the service-level / inventory-value curve...")
    curve = summarize(per_series)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    curve.write_csv(OUTPUT_DIR / "simulation_curve.csv")
    per_series.write_parquet(OUTPUT_DIR / "simulation_per_series.parquet")
    log(f"Wrote {curve.height} curve rows to {OUTPUT_DIR / 'simulation_curve.csv'}")


if __name__ == "__main__":
    main()
