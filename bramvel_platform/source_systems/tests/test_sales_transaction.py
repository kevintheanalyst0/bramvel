import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import sales_transaction
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def generated(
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


def test_non_eur_line_amounts_are_converted_to_local_currency(generated, exchange_rate_snapshots):
    """Regression test for the bug found in EATP-002: gross/discount/net/tax
    amounts used to be computed directly from unit_price_eur for every
    country, correct only for EUR ones by coincidence. A Colombia/Mexico/
    Chile line's gross_amount must equal quantity times the EUR price
    converted to the rate as of its transaction's own month — not the raw
    EUR price. The rate lookup is keyed by transaction_date's month, not the
    batch/file month: late-arriving transactions (see module docstring) land
    in a later file than the month they actually occurred in, so the file
    month is the wrong key for the rate that was actually applied.
    """
    transactions, lines = generated
    currency_by_country = {c.code: c.currency for c in parameters.COUNTRIES}
    rate_by_currency_and_month = {
        (currency, rate_month): rate
        for rate_month, rate_df in exchange_rate_snapshots.items()
        for currency, rate in zip(rate_df["currency_code"], rate_df["rate_to_eur"], strict=True)
    }
    checked_any = False

    for month, txn_df in transactions.items():
        line_df = lines[month]
        joined = line_df.join(
            txn_df.select(["transaction_id", "country_code", "transaction_date"]),
            on="transaction_id",
            how="left",
        )
        non_eur = joined.filter(pl.col("country_code").is_in(["MX", "CO", "CL"]))
        if non_eur.height == 0:
            continue

        sample = non_eur.sample(n=min(50, non_eur.height), seed=1)
        for row in sample.iter_rows(named=True):
            txn_date = row["transaction_date"]
            rate_month = txn_date.replace(day=1)
            rate = rate_by_currency_and_month[
                (currency_by_country[row["country_code"]], rate_month)
            ]
            expected_gross = round(row["quantity"] * (row["unit_price_eur"] / rate), 2)
            assert abs(row["gross_amount"] - expected_gross) < 0.06
            checked_any = True

    assert checked_any, "no non-EUR (MX/CO/CL) lines were generated to check"


def test_eur_country_line_amounts_are_unchanged_by_conversion(generated):
    """ES/PT/FR use rate_to_eur = 1.0, so this is the case the original bug
    was invisible in: local amount must still equal quantity x unit_price_eur.
    """
    transactions, lines = generated
    checked_any = False

    for month, txn_df in transactions.items():
        line_df = lines[month]
        joined = line_df.join(
            txn_df.select(["transaction_id", "country_code"]), on="transaction_id", how="left"
        )
        eur_country = joined.filter(pl.col("country_code").is_in(["ES", "PT", "FR"]))
        if eur_country.height == 0:
            continue

        sample = eur_country.sample(n=min(50, eur_country.height), seed=1)
        for row in sample.iter_rows(named=True):
            expected_gross = round(row["quantity"] * row["unit_price_eur"], 2)
            assert abs(row["gross_amount"] - expected_gross) < 0.06
            checked_any = True

    assert checked_any, "no EUR-country lines were generated to check"


def test_deterministic_across_runs(
    store_df,
    customer_snapshots,
    product_snapshots,
    exchange_rate_snapshots,
    inventory_position_df,
    generated,
):
    txn_a, lines_a = generated
    txn_b, lines_b = sales_transaction.generate(
        rng_for("sales_transaction"),
        _PROFILE.factor,
        store_df,
        customer_snapshots,
        product_snapshots,
        exchange_rate_snapshots,
        inventory_position_df,
    )
    for month in txn_a:
        assert txn_a[month].equals(txn_b[month])
        assert lines_a[month].equals(lines_b[month])
