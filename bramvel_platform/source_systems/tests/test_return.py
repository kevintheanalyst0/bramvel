import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import return_, sales_transaction
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")

pytestmark = pytest.mark.slow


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
def generated(sales_generated):
    txns, lines = sales_generated
    return return_.generate(rng_for("return"), txns, lines)


def test_one_batch_per_month(generated):
    assert len(generated) == 60


def test_return_rate_is_close_to_documented_blend(generated, sales_generated):
    _, lines = sales_generated
    total_returns = sum(df.height for df in generated.values())
    total_lines = sum(df.height for df in lines.values())
    rate = total_returns / total_lines
    lo = min(parameters.RETURN_RATE_STORE, parameters.RETURN_RATE_ECOMMERCE)
    hi = max(parameters.RETURN_RATE_STORE, parameters.RETURN_RATE_ECOMMERCE)
    assert lo - 0.01 < rate < hi + 0.01


def test_every_original_sales_line_id_exists(generated, sales_generated):
    _, lines = sales_generated
    all_line_ids = set()
    for df in lines.values():
        all_line_ids.update(df["line_id"].to_list())
    all_returns = pl.concat(list(generated.values()))
    assert set(all_returns["original_sales_line_id"].to_list()) <= all_line_ids


def test_return_date_on_or_after_original_transaction(generated, sales_generated):
    txns, _lines = sales_generated
    txn_date_by_id = {}
    for df in txns.values():
        txn_date_by_id.update(
            dict(zip(df["transaction_id"].to_list(), df["transaction_date"].to_list(), strict=True))
        )

    all_returns = pl.concat(list(generated.values()))
    sample = all_returns.sample(n=min(300, all_returns.height), seed=1)
    for row in sample.iter_rows(named=True):
        original_date = txn_date_by_id[row["original_transaction_id"]]
        assert row["return_date"] >= original_date


def test_disposition_values_are_documented(generated):
    all_returns = pl.concat(list(generated.values()))
    assert set(all_returns["disposition"].unique().to_list()) == {"RESTOCKED", "WRITTEN_OFF"}


def test_refund_amount_never_negative(generated):
    all_returns = pl.concat(list(generated.values()))
    assert all_returns["refund_amount"].min() >= 0


def test_return_ids_are_unique(generated):
    all_returns = pl.concat(list(generated.values()))
    assert all_returns["return_id"].n_unique() == all_returns.height


def test_deterministic_across_runs(sales_generated, generated):
    txns, lines = sales_generated
    other = return_.generate(rng_for("return"), txns, lines)
    for month in generated:
        assert generated[month].equals(other[month])
