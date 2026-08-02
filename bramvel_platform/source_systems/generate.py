"""CLI entry point for the source-system data generator.

Usage:
    uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101
"""

import argparse
import gc
from datetime import date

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
    gl_entry,
    inventory_movement,
    inventory_position,
    product,
    purchase_order,
    return_,
    sales_transaction,
    service_case,
    shipment,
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


def _drop_from_context(context: dict, *keys: str) -> None:
    """Free entities no later stage will read, once their last consumer has run.

    Every stage's inputs come from `context`, and each entity's full
    multi-year history stays resident until here -- nothing is re-read from
    the just-written Parquet files. Dropping a key as soon as its last
    consuming stage returns keeps peak RSS bounded by what's still needed,
    not by the sum of everything ever generated in the run.
    """
    for key in keys:
        context.pop(key, None)
    gc.collect()


def run_stage_1(master_seed: int) -> dict:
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
    return {"exchange_rate_snapshots": rate_snapshots}


def run_stage_2(master_seed: int, context: dict) -> dict:
    """supplier, product, store, warehouse, department — the master/reference layer.

    Returns a context dict later stages read from, so they don't need to
    re-read already-generated entities from disk.
    """
    snapshot_period = parameters.HISTORY_END

    store_df = store.generate(seeds.rng_for("store", master_seed))
    warehouse_df = warehouse.generate()
    department_df = department.generate(warehouse_df)
    supplier_df = supplier.generate(seeds.rng_for("supplier", master_seed))

    for entity_name, df in (
        ("supplier", supplier_df),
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

    context.update(
        {
            "store": store_df,
            "warehouse": warehouse_df,
            "department": department_df,
            "supplier": supplier_df,
            "product_snapshots": product_snapshots,
        }
    )
    return context


def run_stage_3(master_seed: int, context: dict) -> dict:
    """employee — the workforce layer."""
    snapshots = employee.generate(
        seeds.rng_for("employee", master_seed), context["department"], context["store"]
    )
    for period, month_df in snapshots.items():
        io.write_parquet(
            month_df,
            entity="employee",
            period=period,
            source_system="hris",
            batch_id=_batch_id(master_seed, period),
        )
    context["employee_snapshots"] = snapshots
    return context


def run_stage_4(master_seed: int, profile_customers: int, context: dict) -> dict:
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
    context["customer_snapshots"] = snapshots
    return context


def run_stage_5(master_seed: int, profile_factor: float, context: dict) -> dict:
    """purchase_order, purchase_order_line, goods_receipt — the procurement layer."""
    orders, lines, receipts = purchase_order.generate(
        seeds.rng_for("purchase_order", master_seed),
        profile_factor,
        context["supplier"],
        context["warehouse"],
        context["department"],
        context["employee_snapshots"],
        context["product_snapshots"],
    )
    for period, df in orders.items():
        io.write_parquet(
            df,
            entity="purchase_order",
            period=period,
            source_system=_ERP_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )
    for period, df in lines.items():
        io.write_parquet(
            df,
            entity="purchase_order_line",
            period=period,
            source_system=_ERP_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )
    for period, df in receipts.items():
        io.write_parquet(
            df,
            entity="goods_receipt",
            period=period,
            source_system="wms",
            batch_id=_batch_id(master_seed, period),
        )
    context["purchase_order_batches"] = orders
    context["purchase_order_line_batches"] = lines
    context["goods_receipt_batches"] = receipts
    return context


def run_stage_6(master_seed: int, profile_factor: float, context: dict) -> dict:
    """inventory_position — the one-time opening stock position."""
    opening_product_df = context["product_snapshots"][parameters.HISTORY_START]
    position_df = inventory_position.generate(
        seeds.rng_for("inventory_position", master_seed),
        profile_factor,
        context["store"],
        context["warehouse"],
        opening_product_df,
    )
    io.write_parquet(
        position_df,
        entity="inventory_position",
        period=parameters.HISTORY_START,
        source_system="wms",
        batch_id=_batch_id(master_seed, parameters.HISTORY_START),
    )
    context["inventory_position"] = position_df
    return context


def run_stage_7(master_seed: int, profile_factor: float, context: dict) -> dict:
    """sales_transaction, sales_line — the sales layer."""
    transactions, lines = sales_transaction.generate(
        seeds.rng_for("sales_transaction", master_seed),
        profile_factor,
        context["store"],
        context["customer_snapshots"],
        context["product_snapshots"],
        context["exchange_rate_snapshots"],
        context["inventory_position"],
    )
    for period, df in transactions.items():
        io.write_parquet(
            df,
            entity="sales_transaction",
            period=period,
            source_system="pos",
            batch_id=_batch_id(master_seed, period),
        )
    for period, df in lines.items():
        io.write_parquet(
            df,
            entity="sales_line",
            period=period,
            source_system="pos",
            batch_id=_batch_id(master_seed, period),
        )
    context["sales_transaction_batches"] = transactions
    context["sales_line_batches"] = lines
    return context


def run_stage_8(master_seed: int, context: dict) -> None:
    """inventory_movement, inventory_snapshot — the recurring inventory layer."""
    movements, snapshots = inventory_movement.generate(
        seeds.rng_for("inventory_movement", master_seed),
        context["store"],
        context["warehouse"],
        context["inventory_position"],
        context["purchase_order_line_batches"],
        context["goods_receipt_batches"],
        context["sales_transaction_batches"],
        context["sales_line_batches"],
        context["product_snapshots"],
    )
    for period, df in movements.items():
        io.write_parquet(
            df,
            entity="inventory_movement",
            period=period,
            source_system="wms",
            batch_id=_batch_id(master_seed, period),
        )
    for period, df in snapshots.items():
        io.write_parquet(
            df,
            entity="inventory_snapshot",
            period=period,
            source_system="wms",
            batch_id=_batch_id(master_seed, period),
        )


def run_stage_9(master_seed: int, context: dict) -> None:
    """return — customer returns of previously sold lines."""
    returns = return_.generate(
        seeds.rng_for("return", master_seed),
        context["sales_transaction_batches"],
        context["sales_line_batches"],
    )
    for period, df in returns.items():
        io.write_parquet(
            df,
            entity="return",
            period=period,
            source_system="pos",
            batch_id=_batch_id(master_seed, period),
        )


def run_stage_10(master_seed: int, context: dict) -> None:
    """shipment — DC/RW/store/customer shipment legs."""
    shipments = shipment.generate(
        seeds.rng_for("shipment", master_seed),
        context["warehouse"],
        context["sales_transaction_batches"],
        context["sales_line_batches"],
    )
    for period, df in shipments.items():
        io.write_parquet(
            df,
            entity="shipment",
            period=period,
            source_system="tms",
            batch_id=_batch_id(master_seed, period),
        )


def run_stage_11(master_seed: int, profile_factor: float, context: dict) -> None:
    """gl_entry, ap_invoice — the finance layer."""
    entries, invoices = gl_entry.generate(
        seeds.rng_for("gl_entry", master_seed),
        profile_factor,
        context["warehouse"],
        context["employee_snapshots"],
        context["exchange_rate_snapshots"],
        context["purchase_order_batches"],
        context["purchase_order_line_batches"],
        context["goods_receipt_batches"],
        context["sales_transaction_batches"],
        context["sales_line_batches"],
        context["inventory_position"],
    )
    for period, df in entries.items():
        io.write_parquet(
            df,
            entity="gl_entry",
            period=period,
            source_system=_ERP_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )
    for period, df in invoices.items():
        io.write_parquet(
            df,
            entity="ap_invoice",
            period=period,
            source_system=_ERP_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )


def run_stage_12(master_seed: int, context: dict) -> None:
    """service_case — customer service cases."""
    cases = service_case.generate(
        seeds.rng_for("service_case", master_seed),
        context["employee_snapshots"],
        context["sales_transaction_batches"],
    )
    for period, df in cases.items():
        io.write_parquet(
            df,
            entity="service_case",
            period=period,
            source_system="crm",
            batch_id=_batch_id(master_seed, period),
        )


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    scale_profile = parameters.get_scale_profile(args.profile)
    context = run_stage_1(args.seed)
    context = run_stage_2(args.seed, context)
    context = run_stage_3(args.seed, context)
    context = run_stage_4(args.seed, scale_profile.customers, context)
    context = run_stage_5(args.seed, scale_profile.factor, context)
    context = run_stage_6(args.seed, scale_profile.factor, context)
    context = run_stage_7(args.seed, scale_profile.factor, context)
    _drop_from_context(context, "customer_snapshots")  # last read in stage 7
    run_stage_8(args.seed, context)
    _drop_from_context(context, "product_snapshots")  # last read in stage 8
    run_stage_9(args.seed, context)
    run_stage_10(args.seed, context)
    run_stage_11(args.seed, scale_profile.factor, context)
    _drop_from_context(
        context,
        "inventory_position",
        "purchase_order_batches",
        "purchase_order_line_batches",
        "goods_receipt_batches",
        "exchange_rate_snapshots",
    )  # last read in stage 11
    run_stage_12(args.seed, context)


if __name__ == "__main__":
    main()
