import polars as pl
import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import sales_transaction, shipment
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
def generated(warehouse_df, sales_generated):
    txns, lines = sales_generated
    return shipment.generate(rng_for("shipment"), warehouse_df, txns, lines)


def test_one_batch_per_month(generated):
    assert len(generated) == 60


def test_click_and_collect_orders_get_one_leg_to_a_store(generated, sales_generated):
    txns, _lines = sales_generated
    all_ship = pl.concat(list(generated.values()))
    n_cc = sum(df.filter(df["channel"] == "click_and_collect").height for df in txns.values())
    store_legs = all_ship.filter(all_ship["destination_type"] == "store")
    assert store_legs.height == n_cc
    assert (store_legs["leg_number"] == 1).all()
    assert store_legs["parent_shipment_id"].null_count() == store_legs.height


def test_pure_ecommerce_orders_get_two_linked_legs(generated, sales_generated):
    txns, _lines = sales_generated
    all_ship = pl.concat(list(generated.values()))
    n_ecom = sum(df.filter(df["channel"] == "ecommerce").height for df in txns.values())

    leg1 = all_ship.filter(
        (all_ship["destination_type"] == "warehouse") & (all_ship["leg_number"] == 1)
    )
    leg2 = all_ship.filter(all_ship["destination_type"] == "customer")
    assert leg1.height == n_ecom
    assert leg2.height == n_ecom
    assert leg2["parent_shipment_id"].null_count() == 0
    assert set(leg2["parent_shipment_id"].to_list()) <= set(leg1["shipment_id"].to_list())


def test_failed_shipments_have_no_actual_delivery_date(generated):
    all_ship = pl.concat(list(generated.values()))
    failed = all_ship.filter(all_ship["status"] == "FAILED")
    assert failed.height > 0
    assert failed["actual_delivery_date"].null_count() == failed.height


def test_delivered_shipments_have_an_actual_delivery_date(generated):
    all_ship = pl.concat(list(generated.values()))
    delivered = all_ship.filter(all_ship["status"] == "DELIVERED")
    assert delivered["actual_delivery_date"].null_count() == 0


def test_weight_and_freight_are_never_negative(generated):
    all_ship = pl.concat(list(generated.values()))
    assert all_ship["weight_kg"].min() > 0
    assert all_ship["freight_cost_eur"].min() > 0


def test_shipment_ids_are_unique(generated):
    all_ship = pl.concat(list(generated.values()))
    assert all_ship["shipment_id"].n_unique() == all_ship.height


def test_dispatch_before_or_on_promised_date(generated):
    all_ship = pl.concat(list(generated.values()))
    sample = all_ship.sample(n=min(300, all_ship.height), seed=1)
    for row in sample.iter_rows(named=True):
        assert row["dispatch_date"] <= row["promised_delivery_date"]


def test_deterministic_across_runs(warehouse_df, sales_generated, generated):
    txns, lines = sales_generated
    other = shipment.generate(rng_for("shipment"), warehouse_df, txns, lines)
    for month in generated:
        assert generated[month].equals(other[month])
