import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import customer, product, sales_transaction, store
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")


@pytest.fixture(scope="module")
def store_df():
    return store.generate(rng_for("store"))


@pytest.fixture(scope="module")
def product_snapshots():
    snapshots, _ = product.generate(rng_for("product"))
    return snapshots


@pytest.fixture(scope="module")
def customer_snapshots():
    snapshots, _ = customer.generate(rng_for("customer"), _PROFILE.customers)
    return snapshots


@pytest.fixture(scope="module")
def generated(store_df, customer_snapshots, product_snapshots):
    return sales_transaction.generate(
        rng_for("sales_transaction"),
        _PROFILE.factor,
        store_df,
        customer_snapshots,
        product_snapshots,
    )


def test_one_batch_per_month_for_each_entity(generated):
    transactions, lines = generated
    assert len(transactions) == 60
    assert len(lines) == 60


def test_channel_values_are_documented(generated):
    transactions, _ = generated
    all_txn = pl.concat(list(transactions.values()))
    assert set(all_txn["channel"].unique().to_list()) <= {"store", "ecommerce", "click_and_collect"}


def test_click_and_collect_has_a_store_id(generated):
    transactions, _ = generated
    all_txn = pl.concat(list(transactions.values()))
    cc = all_txn.filter(all_txn["channel"] == "click_and_collect")
    assert cc.height > 0
    assert cc["store_id"].null_count() == 0


def test_pure_ecommerce_has_no_store_id(generated):
    transactions, _ = generated
    all_txn = pl.concat(list(transactions.values()))
    ecom = all_txn.filter(all_txn["channel"] == "ecommerce")
    assert ecom["store_id"].null_count() == ecom.height


def test_identification_rate_close_to_documented_blend(generated):
    transactions, _ = generated
    all_txn = pl.concat(list(transactions.values()))
    identified_share = all_txn["customer_id"].is_not_null().mean()
    assert abs(identified_share - parameters.TRANSACTIONS_WITH_IDENTIFIED_CUSTOMER) < 0.08


def test_avg_lines_per_transaction_is_between_channel_averages(generated):
    transactions, lines = generated
    total_txn = sum(df.height for df in transactions.values())
    total_lines = sum(df.height for df in lines.values())
    avg = total_lines / total_txn
    lo = min(
        parameters.AVERAGE_LINES_PER_ECOMMERCE_ORDER, parameters.AVERAGE_LINES_PER_STORE_TRANSACTION
    )
    hi = max(
        parameters.AVERAGE_LINES_PER_ECOMMERCE_ORDER, parameters.AVERAGE_LINES_PER_STORE_TRANSACTION
    )
    assert lo - 0.5 < avg < hi + 0.5


def test_net_amount_equals_gross_minus_discount(generated):
    _, lines = generated
    all_lines = pl.concat(list(lines.values()))
    sample = all_lines.sample(n=min(500, all_lines.height), seed=1)
    for row in sample.iter_rows(named=True):
        expected = round(row["gross_amount"] - row["discount_amount"], 2)
        assert abs(row["net_amount"] - expected) < 0.06  # currency-rounding defect allowance


def test_promotional_lines_have_a_discount(generated):
    _, lines = generated
    all_lines = pl.concat(list(lines.values()))
    promo = all_lines.filter(all_lines["is_promotional"])
    assert promo.height > 0
    assert (promo["discount_amount"] > 0).all()


def test_non_promotional_lines_have_no_discount(generated):
    _, lines = generated
    all_lines = pl.concat(list(lines.values()))
    non_promo = all_lines.filter(~all_lines["is_promotional"])
    assert (non_promo["discount_amount"] == 0).all()


def test_transaction_ids_are_unique_within_a_month(generated):
    transactions, _ = generated
    last_month = transactions[max(transactions)]
    assert last_month["transaction_id"].n_unique() == last_month.height


def test_deterministic_across_runs(store_df, customer_snapshots, product_snapshots, generated):
    txn_a, lines_a = generated
    txn_b, lines_b = sales_transaction.generate(
        rng_for("sales_transaction"),
        _PROFILE.factor,
        store_df,
        customer_snapshots,
        product_snapshots,
    )
    for month in txn_a:
        assert txn_a[month].equals(txn_b[month])
        assert lines_a[month].equals(lines_b[month])
