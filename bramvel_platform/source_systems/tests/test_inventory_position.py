import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import inventory_position, product, store, warehouse
from bramvel_platform.source_systems.seeds import rng_for


@pytest.fixture(scope="module")
def store_df():
    return store.generate(rng_for("store"))


@pytest.fixture(scope="module")
def warehouse_df():
    return warehouse.generate()


@pytest.fixture(scope="module")
def opening_product_df():
    snapshots, _ = product.generate(rng_for("product"))
    return snapshots[parameters.HISTORY_START]


@pytest.fixture(scope="module")
def generated(store_df, warehouse_df, opening_product_df):
    return inventory_position.generate(
        rng_for("inventory_position"), store_df, warehouse_df, opening_product_df
    )


def test_covers_every_location(generated, store_df, warehouse_df):
    expected = store_df.height + warehouse_df.height
    assert generated["location_id"].n_unique() == expected


def test_all_locations_are_store_or_warehouse(generated):
    assert set(generated["location_type"].unique().to_list()) == {"store", "warehouse"}


def test_fresh_food_absent_from_warehouse_positions(generated, opening_product_df):
    fresh_ids = set(
        opening_product_df.filter(opening_product_df["category"] == "Fresh Food")[
            "product_id"
        ].to_list()
    )
    warehouse_products = set(
        generated.filter(generated["location_type"] == "warehouse")["product_id"].to_list()
    )
    assert fresh_ids.isdisjoint(warehouse_products)


def test_fresh_food_present_in_store_positions(generated, opening_product_df):
    fresh_ids = set(
        opening_product_df.filter(opening_product_df["category"] == "Fresh Food")[
            "product_id"
        ].to_list()
    )
    store_products = set(
        generated.filter(generated["location_type"] == "store")["product_id"].to_list()
    )
    assert fresh_ids & store_products


def test_on_hand_quantity_is_never_negative(generated):
    assert generated["on_hand_quantity"].min() >= 0


def test_position_date_is_history_start(generated):
    assert set(generated["position_date"].unique().to_list()) == {parameters.HISTORY_START}


def test_hyper_stores_carry_more_skus_than_express(generated, store_df):
    hyper_id = store_df.filter(store_df["store_format"] == "hyper")["store_id"][0]
    express_id = store_df.filter(store_df["store_format"] == "express")["store_id"][0]
    hyper_count = generated.filter(generated["location_id"] == hyper_id).height
    express_count = generated.filter(generated["location_id"] == express_id).height
    assert hyper_count > express_count


def test_deterministic_across_runs(store_df, warehouse_df, opening_product_df, generated):
    other = inventory_position.generate(
        rng_for("inventory_position"), store_df, warehouse_df, opening_product_df
    )
    assert generated.equals(other)
