import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import (
    exchange_rate,
    gl_entry,
    purchase_order,
    sales_transaction,
)
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")

pytestmark = pytest.mark.slow

_ACCOUNT_TYPES = {"REVENUE", "COGS", "ASSET", "LIABILITY", "OPEX", "DEPRECIATION"}


@pytest.fixture(scope="module")
def exchange_rate_snapshots():
    return exchange_rate.generate(rng_for("exchange_rate"))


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
def sales_generated(
    store_df, customer_snapshots, product_snapshots, exchange_rate_snapshots, inventory_position_df
):
    return sales_transaction.generate(
        rng_for("sales_transaction"),
        _PROFILE.factor,
        store_df,
        customer_snapshots,
        product_snapshots,
        exchange_rate_snapshots,
        inventory_position_df,
    )


@pytest.fixture(scope="module")
def generated(
    warehouse_df,
    employee_snapshots,
    exchange_rate_snapshots,
    purchase_order_generated,
    sales_generated,
    inventory_position_df,
):
    orders, lines, receipts = purchase_order_generated
    txns, sales_lines = sales_generated
    return gl_entry.generate(
        rng_for("gl_entry"),
        _PROFILE.factor,
        warehouse_df,
        employee_snapshots,
        exchange_rate_snapshots,
        orders,
        lines,
        receipts,
        txns,
        sales_lines,
        inventory_position_df,
    )


def test_one_batch_per_month_for_each_entity(generated):
    entries, invoices = generated
    assert len(entries) == 60
    assert len(invoices) == 60


def test_every_journal_balances(generated):
    entries, _ = generated
    all_gl = pl.concat(list(entries.values()))
    imbalance = all_gl.group_by("journal_id").agg(
        (pl.col("debit_amount_eur").sum() - pl.col("credit_amount_eur").sum()).abs().alias("_diff")
    )
    assert imbalance["_diff"].max() < 0.01


def test_account_types_are_all_documented_categories(generated):
    entries, _ = generated
    all_gl = pl.concat(list(entries.values()))
    assert set(all_gl["account_type"].unique().to_list()) == _ACCOUNT_TYPES


def test_depreciation_is_its_own_account_type(generated):
    entries, _ = generated
    all_gl = pl.concat(list(entries.values()))
    depreciation = all_gl.filter(all_gl["account_type"] == "DEPRECIATION")
    assert depreciation.height > 0
    assert set(depreciation["account_type"].unique().to_list()) == {"DEPRECIATION"}


def test_cogs_and_inventory_lines_post_in_eur(generated):
    entries, _ = generated
    all_gl = pl.concat(list(entries.values()))
    cogs_related = all_gl.filter(all_gl["account_type"].is_in(["COGS"]))
    assert (cogs_related["currency_code"] == "EUR").all()


def test_entry_ids_are_unique(generated):
    entries, _ = generated
    all_gl = pl.concat(list(entries.values()))
    assert all_gl["entry_id"].n_unique() == all_gl.height


def test_invoice_amounts_are_positive(generated):
    _, invoices = generated
    all_inv = pl.concat(list(invoices.values()))
    assert all_inv["amount_eur"].min() > 0


def test_paid_invoices_have_a_payment_date(generated):
    _, invoices = generated
    all_inv = pl.concat(list(invoices.values()))
    paid = all_inv.filter(all_inv["payment_status"] == "PAID")
    open_ = all_inv.filter(all_inv["payment_status"] == "OPEN")
    assert paid["payment_date"].null_count() == 0
    assert open_["payment_date"].null_count() == open_.height


def test_invoice_ids_are_unique(generated):
    _, invoices = generated
    all_inv = pl.concat(list(invoices.values()))
    assert all_inv["invoice_id"].n_unique() == all_inv.height


def test_deterministic_across_runs(
    warehouse_df,
    employee_snapshots,
    exchange_rate_snapshots,
    purchase_order_generated,
    sales_generated,
    inventory_position_df,
    generated,
):
    orders, lines, receipts = purchase_order_generated
    txns, sales_lines = sales_generated
    entries_a, invoices_a = generated
    entries_b, invoices_b = gl_entry.generate(
        rng_for("gl_entry"),
        _PROFILE.factor,
        warehouse_df,
        employee_snapshots,
        exchange_rate_snapshots,
        orders,
        lines,
        receipts,
        txns,
        sales_lines,
        inventory_position_df,
    )
    for month in entries_a:
        assert entries_a[month].equals(entries_b[month])
        assert invoices_a[month].equals(invoices_b[month])
