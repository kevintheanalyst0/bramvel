"""CLI entry point for the source-system data generator.

Usage:
    uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101
"""

import argparse
from datetime import date

import polars as pl

from bramvel_platform.lib import io, parameters
from bramvel_platform.source_systems import ground_truth, seeds
from bramvel_platform.source_systems.entities import (
    currency,
    customer,
    date_dim,
    department,
    employee,
    exchange_rate,
    geography,
    product,
    store,
    supplier,
    warehouse,
)

_REFERENCE_SOURCE_SYSTEM = "reference"
_ERP_SOURCE_SYSTEM = "erp"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Bramvel's synthetic source-system data.")
    parser.add_argument("--profile", choices=sorted(parameters.SCALE_PROFILES), default="dev")
    parser.add_argument("--seed", type=int, default=parameters.MASTER_SEED)
    return parser.parse_args(argv)


def _batch_id(master_seed: int, period: date) -> str:
    return f"gen-{master_seed}-{period.strftime('%Y%m')}"


def run_stage_1(master_seed: int) -> None:
    """geography, currency, exchange_rate, date — the static and reference layer."""
    snapshot_period = parameters.HISTORY_END

    for entity_name, df in (
        ("geography", geography.generate()),
        ("currency", currency.generate()),
        ("date", date_dim.generate()),
    ):
        io.write_parquet(
            df,
            entity=entity_name,
            period=snapshot_period,
            source_system=_REFERENCE_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, snapshot_period),
        )

    rate_snapshots = exchange_rate.generate(seeds.rng_for("exchange_rate", master_seed))
    for period, month_df in rate_snapshots.items():
        io.write_parquet(
            month_df,
            entity="exchange_rate",
            period=period,
            source_system=_REFERENCE_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )


def run_stage_2(master_seed: int) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """supplier, product, store, warehouse, department — the master/reference layer.

    Returns (store_df, warehouse_df, department_df) for stage 3 to reuse.
    """
    snapshot_period = parameters.HISTORY_END

    store_df = store.generate(seeds.rng_for("store", master_seed))
    warehouse_df = warehouse.generate()
    department_df = department.generate(warehouse_df)

    for entity_name, df in (
        ("supplier", supplier.generate(seeds.rng_for("supplier", master_seed))),
        ("store", store_df),
        ("warehouse", warehouse_df),
        ("department", department_df),
    ):
        io.write_parquet(
            df,
            entity=entity_name,
            period=snapshot_period,
            source_system=_ERP_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, snapshot_period),
        )

    product_snapshots, conflicts = product.generate(seeds.rng_for("product", master_seed))
    for period, month_df in product_snapshots.items():
        io.write_parquet(
            month_df,
            entity="product",
            period=period,
            source_system=_ERP_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )
    ground_truth.write_product_attribute_conflicts(conflicts)

    return store_df, warehouse_df, department_df


def run_stage_3(master_seed: int, department_df: pl.DataFrame, store_df: pl.DataFrame) -> None:
    """employee — the workforce layer."""
    snapshots = employee.generate(seeds.rng_for("employee", master_seed), department_df, store_df)
    for period, month_df in snapshots.items():
        io.write_parquet(
            month_df,
            entity="employee",
            period=period,
            source_system="hris",
            batch_id=_batch_id(master_seed, period),
        )


def run_stage_4(master_seed: int, profile_customers: int) -> None:
    """customer — the loyalty member base."""
    snapshots, duplicate_pairs = customer.generate(
        seeds.rng_for("customer", master_seed), profile_customers
    )
    for period, month_df in snapshots.items():
        io.write_parquet(
            month_df,
            entity="customer",
            period=period,
            source_system="crm",
            batch_id=_batch_id(master_seed, period),
        )
    ground_truth.write_customer_duplicate_pairs(duplicate_pairs)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    scale_profile = parameters.get_scale_profile(args.profile)
    run_stage_1(args.seed)
    store_df, _warehouse_df, department_df = run_stage_2(args.seed)
    run_stage_3(args.seed, department_df, store_df)
    run_stage_4(args.seed, scale_profile.customers)


if __name__ == "__main__":
    main()
