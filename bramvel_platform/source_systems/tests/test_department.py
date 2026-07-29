import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import department, warehouse


def _counts_by(df, column):
    counts = df.group_by(column).len()
    return dict(zip(counts[column].to_list(), counts["len"].to_list(), strict=True))


@pytest.fixture(scope="module")
def warehouse_df():
    return warehouse.generate()


def test_total_rows_matches_documented_total(warehouse_df):
    df = department.generate(warehouse_df)
    assert df.height == parameters.TOTAL_DEPARTMENTS


def test_group_totals_match_documented_figures(warehouse_df):
    df = department.generate(warehouse_df)
    counts = _counts_by(df, "department_group")
    assert counts["corporate"] == parameters.DEPARTMENTS_CORPORATE
    assert counts["distribution_centre"] == parameters.DEPARTMENTS_DISTRIBUTION_CENTRES
    assert counts["regional_warehouse"] == parameters.DEPARTMENTS_REGIONAL_WAREHOUSES
    assert counts["store_operations"] == parameters.DEPARTMENTS_STORE_OPERATIONS


def test_department_ids_are_unique(warehouse_df):
    df = department.generate(warehouse_df)
    assert df["department_id"].n_unique() == df.height


def test_every_dc_and_rw_department_has_a_real_warehouse_id(warehouse_df):
    df = department.generate(warehouse_df)
    known_ids = set(warehouse_df["warehouse_id"].to_list())

    dc_rw = df.filter(df["department_group"].is_in(["distribution_centre", "regional_warehouse"]))
    assert dc_rw["warehouse_id"].null_count() == 0
    assert set(dc_rw["warehouse_id"].to_list()) <= known_ids


def test_corporate_and_store_departments_have_no_warehouse_id(warehouse_df):
    df = department.generate(warehouse_df)
    other = df.filter(df["department_group"].is_in(["corporate", "store_operations"]))
    assert other["warehouse_id"].null_count() == other.height


def test_deterministic(warehouse_df):
    a = department.generate(warehouse_df)
    b = department.generate(warehouse_df)
    assert a.equals(b)
