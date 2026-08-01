import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import sales_transaction, service_case
from bramvel_platform.source_systems.seeds import rng_for

_PROFILE = parameters.get_scale_profile("test")

pytestmark = pytest.mark.slow

_CASE_TYPES = {"DELIVERY", "PRODUCT_QUALITY", "RETURN", "BILLING", "LOYALTY", "OTHER"}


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
def generated(employee_snapshots, sales_generated):
    txns, _lines = sales_generated
    return service_case.generate(rng_for("service_case"), employee_snapshots, txns)


def test_one_batch_per_month(generated):
    assert len(generated) == 60


def test_case_types_are_all_documented(generated):
    all_cases = pl.concat(list(generated.values()))
    assert set(all_cases["case_type"].unique().to_list()) <= _CASE_TYPES


def test_linkage_rate_matches_documented_figure(generated):
    all_cases = pl.concat(list(generated.values()))
    rate = all_cases["related_transaction_id"].is_not_null().mean()
    assert abs(rate - 0.71) < 0.03


def test_satisfaction_capture_rate_among_closed_matches_documented_figure(generated):
    all_cases = pl.concat(list(generated.values()))
    closed = all_cases.filter(all_cases["status"] == "CLOSED")
    rate = closed["satisfaction_score"].is_not_null().mean()
    assert abs(rate - 0.22) < 0.05


def test_satisfaction_score_within_bounds(generated):
    all_cases = pl.concat(list(generated.values()))
    scored = all_cases.filter(all_cases["satisfaction_score"].is_not_null())
    assert scored["satisfaction_score"].min() >= 1
    assert scored["satisfaction_score"].max() <= 5


def test_open_cases_have_no_closed_at(generated):
    all_cases = pl.concat(list(generated.values()))
    open_cases = all_cases.filter(all_cases["status"] == "OPEN")
    assert open_cases["closed_at"].null_count() == open_cases.height


def test_closed_cases_have_closed_at_after_opened_at(generated):
    all_cases = pl.concat(list(generated.values()))
    closed = all_cases.filter(all_cases["status"] == "CLOSED")
    assert (closed["closed_at"] > closed["opened_at"]).all()


def test_unlinked_cases_have_no_customer_id(generated):
    all_cases = pl.concat(list(generated.values()))
    unlinked = all_cases.filter(all_cases["related_transaction_id"].is_null())
    assert unlinked["customer_id"].null_count() == unlinked.height


def test_case_ids_are_unique(generated):
    all_cases = pl.concat(list(generated.values()))
    assert all_cases["case_id"].n_unique() == all_cases.height


def test_deterministic_across_runs(employee_snapshots, sales_generated, generated):
    txns, _lines = sales_generated
    other = service_case.generate(rng_for("service_case"), employee_snapshots, txns)
    for month in generated:
        assert generated[month].equals(other[month])
