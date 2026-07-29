import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import (
    department,
    employee,
    product,
    purchase_order,
    store,
    supplier,
    warehouse,
)
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")


@pytest.fixture(scope="module")
def supplier_df():
    return supplier.generate(rng_for("supplier"))


@pytest.fixture(scope="module")
def store_df():
    return store.generate(rng_for("store"))


@pytest.fixture(scope="module")
def warehouse_df():
    return warehouse.generate()


@pytest.fixture(scope="module")
def department_df(warehouse_df):
    return department.generate(warehouse_df)


@pytest.fixture(scope="module")
def product_snapshots():
    snapshots, _ = product.generate(rng_for("product"))
    return snapshots


@pytest.fixture(scope="module")
def employee_snapshots(department_df, store_df):
    return employee.generate(rng_for("employee"), department_df, store_df)


@pytest.fixture(scope="module")
def generated(supplier_df, warehouse_df, department_df, employee_snapshots, product_snapshots):
    return purchase_order.generate(
        rng_for("purchase_order"),
        _PROFILE.factor,
        supplier_df,
        warehouse_df,
        department_df,
        employee_snapshots,
        product_snapshots,
    )


def test_one_batch_per_month_for_each_entity(generated):
    orders, lines, receipts = generated
    assert len(orders) == 60
    assert len(lines) == 60
    assert len(receipts) == 60


def test_total_orders_close_to_documented_volume(generated):
    orders, _, _ = generated
    total = sum(df.height for df in orders.values())
    expected = parameters.PURCHASE_ORDERS_ISSUED_PER_YEAR * _PROFILE.factor * 5
    assert abs(total - expected) / expected < 0.10


def test_avg_lines_per_order_matches_derived_ratio(generated):
    orders, lines, _ = generated
    total_orders = sum(df.height for df in orders.values())
    total_lines = sum(df.height for df in lines.values())
    avg = total_lines / total_orders
    assert abs(avg - purchase_order.AVG_LINES_PER_PO) / purchase_order.AVG_LINES_PER_PO < 0.10


def test_line_status_is_one_of_the_documented_values(generated):
    _, lines, _ = generated
    for df in lines.values():
        if df.height:
            assert set(df["status"].unique().to_list()) <= {"RECEIVED", "CANCELLED", "OPEN"}


def test_cancelled_lines_have_no_receipt(generated):
    _, lines, receipts = generated
    all_lines = pl.concat(list(lines.values()))
    all_receipts = pl.concat(list(receipts.values()))
    cancelled_ids = set(
        all_lines.filter(all_lines["status"] == "CANCELLED")["po_line_id"].to_list()
    )
    receipted_ids = set(all_receipts["po_line_id"].to_list())
    assert cancelled_ids.isdisjoint(receipted_ids)


def test_open_lines_have_no_receipt(generated):
    _, lines, receipts = generated
    all_lines = pl.concat(list(lines.values()))
    all_receipts = pl.concat(list(receipts.values()))
    open_ids = set(all_lines.filter(all_lines["status"] == "OPEN")["po_line_id"].to_list())
    receipted_ids = set(all_receipts["po_line_id"].to_list())
    assert open_ids.isdisjoint(receipted_ids)


def test_received_lines_have_at_least_one_receipt(generated):
    _, lines, receipts = generated
    all_lines = pl.concat(list(lines.values()))
    all_receipts = pl.concat(list(receipts.values()))
    received_ids = set(all_lines.filter(all_lines["status"] == "RECEIVED")["po_line_id"].to_list())
    receipted_ids = set(all_receipts["po_line_id"].to_list())
    assert received_ids <= receipted_ids


def test_unit_cost_is_below_selling_price_by_gross_margin(generated, product_snapshots):
    # Prices change month to month (product.py), so unit_cost must be checked
    # against the price as of the *order's own month* — not a price merged
    # across all months, which would silently collapse to the last one.
    _, lines, _ = generated
    for month, df in lines.items():
        if not df.height:
            continue
        prices = dict(
            zip(
                product_snapshots[month]["product_id"],
                product_snapshots[month]["base_price_eur"],
                strict=True,
            )
        )
        sample = df.sample(n=min(20, df.height), seed=1)
        for row in sample.iter_rows(named=True):
            price = prices.get(row["product_id"])
            if price:
                expected_cost = round(price * (1 - parameters.GROSS_MARGIN), 2)
                assert abs(row["unit_cost_eur"] - expected_cost) < 0.01


def test_deterministic_across_runs(
    supplier_df, warehouse_df, department_df, employee_snapshots, product_snapshots, generated
):
    orders_a, lines_a, receipts_a = generated
    orders_b, lines_b, receipts_b = purchase_order.generate(
        rng_for("purchase_order"),
        _PROFILE.factor,
        supplier_df,
        warehouse_df,
        department_df,
        employee_snapshots,
        product_snapshots,
    )
    for month in orders_a:
        assert orders_a[month].equals(orders_b[month])
        assert lines_a[month].equals(lines_b[month])
        assert receipts_a[month].equals(receipts_b[month])
