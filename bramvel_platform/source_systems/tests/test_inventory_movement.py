import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import (
    inventory_movement,
    inventory_position,
    purchase_order,
    sales_transaction,
)
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")

pytestmark = pytest.mark.slow

_MOVEMENT_TYPES = {
    "RECEIPT",
    "SALE",
    "TRANSFER_IN",
    "TRANSFER_OUT",
    "ADJUSTMENT",
    "SHRINK",
    "RETURN_IN",
    "WRITE_OFF",
}


@pytest.fixture(scope="module")
def purchase_order_generated(
    supplier_df, warehouse_df, department_df, employee_snapshots, product_snapshots
):
    return purchase_order.generate(
        rng_for("purchase_order"),
        _PROFILE.factor,
        supplier_df,
        warehouse_df,
        department_df,
        employee_snapshots,
        product_snapshots,
    )


@pytest.fixture(scope="module")
def sales_generated(store_df, customer_snapshots, product_snapshots, exchange_rate_snapshots):
    return sales_transaction.generate(
        rng_for("sales_transaction"),
        _PROFILE.factor,
        store_df,
        customer_snapshots,
        product_snapshots,
        exchange_rate_snapshots,
    )


@pytest.fixture(scope="module")
def generated(
    store_df,
    warehouse_df,
    opening_product_df,
    purchase_order_generated,
    sales_generated,
    product_snapshots,
):
    position_df = inventory_position.generate(
        rng_for("inventory_position"), store_df, warehouse_df, opening_product_df
    )
    _orders, lines, receipts = purchase_order_generated
    txns, sales_lines = sales_generated
    return inventory_movement.generate(
        rng_for("inventory_movement"),
        store_df,
        warehouse_df,
        position_df,
        lines,
        receipts,
        txns,
        sales_lines,
        product_snapshots,
    )


def test_one_batch_per_month_for_each_entity(generated):
    movements, snapshots = generated
    assert len(movements) == 60
    assert len(snapshots) == 60


def test_movement_types_are_all_documented(generated):
    movements, _ = generated
    all_moves = pl.concat(list(movements.values()))
    assert set(all_moves["movement_type"].unique().to_list()) <= _MOVEMENT_TYPES


def test_every_documented_movement_type_appears(generated):
    movements, _ = generated
    all_moves = pl.concat(list(movements.values()))
    assert set(all_moves["movement_type"].unique().to_list()) == _MOVEMENT_TYPES


def test_receipt_and_transfer_in_are_positive(generated):
    movements, _ = generated
    all_moves = pl.concat(list(movements.values()))
    for movement_type in ("RECEIPT", "TRANSFER_IN", "RETURN_IN"):
        rows = all_moves.filter(all_moves["movement_type"] == movement_type)
        assert (rows["quantity"] > 0).all()


def test_sale_and_transfer_out_are_negative(generated):
    movements, _ = generated
    all_moves = pl.concat(list(movements.values()))
    for movement_type in ("SALE", "TRANSFER_OUT", "SHRINK", "WRITE_OFF"):
        rows = all_moves.filter(all_moves["movement_type"] == movement_type)
        assert (rows["quantity"] < 0).all()


def test_on_hand_quantity_never_negative(generated):
    _, snapshots = generated
    all_snapshots = pl.concat(list(snapshots.values()))
    assert all_snapshots["on_hand_quantity"].min() >= 0


def test_snapshot_dates_are_sundays(generated):
    _, snapshots = generated
    all_snapshots = pl.concat(list(snapshots.values()))
    weekdays = {d.weekday() for d in all_snapshots["snapshot_date"].unique().to_list()}
    assert weekdays == {6}


def test_movement_ids_are_unique(generated):
    movements, _ = generated
    all_moves = pl.concat(list(movements.values()))
    assert all_moves["movement_id"].n_unique() == all_moves.height


def test_snapshot_ids_are_unique(generated):
    _, snapshots = generated
    all_snapshots = pl.concat(list(snapshots.values()))
    assert all_snapshots["snapshot_id"].n_unique() == all_snapshots.height


def test_deterministic_across_runs(
    store_df,
    warehouse_df,
    opening_product_df,
    purchase_order_generated,
    sales_generated,
    product_snapshots,
    generated,
):
    position_df = inventory_position.generate(
        rng_for("inventory_position"), store_df, warehouse_df, opening_product_df
    )
    _orders, lines, receipts = purchase_order_generated
    txns, sales_lines = sales_generated

    movements_a, snapshots_a = generated
    movements_b, snapshots_b = inventory_movement.generate(
        rng_for("inventory_movement"),
        store_df,
        warehouse_df,
        position_df,
        lines,
        receipts,
        txns,
        sales_lines,
        product_snapshots,
    )
    for month in movements_a:
        assert movements_a[month].equals(movements_b[month])
        assert snapshots_a[month].equals(snapshots_b[month])
