from datetime import date

import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import department, employee, store, warehouse
from bramvel_platform.source_systems.seeds import rng_for


@pytest.fixture(scope="module")
def department_df():
    return department.generate(warehouse.generate())


@pytest.fixture(scope="module")
def store_df():
    return store.generate(rng_for("store"))


@pytest.fixture(scope="module")
def snapshots(department_df, store_df):
    return employee.generate(rng_for("employee"), department_df, store_df)


def test_one_snapshot_per_month_of_history(snapshots):
    assert len(snapshots) == 60


def test_opening_headcount_matches_documented_total(snapshots):
    opening_month = min(snapshots)
    assert snapshots[opening_month].height == parameters.EMPLOYEES


def test_headcount_stays_close_to_documented_total(snapshots):
    for df in snapshots.values():
        assert abs(df.height - parameters.EMPLOYEES) / parameters.EMPLOYEES < 0.10


def test_november_headcount_is_seasonally_inflated(snapshots):
    for year in range(2021, 2026):
        october = snapshots[date(year, 10, 1)].height
        november = snapshots[date(year, 11, 1)].height
        assert november > october


def test_january_headcount_drops_back_after_season(snapshots):
    for year in range(2022, 2026):
        december = snapshots[date(year - 1, 12, 1)].height
        january = snapshots[date(year, 1, 1)].height
        assert january < december


def test_employee_ids_are_unique_within_a_month(snapshots):
    last_month = max(snapshots)
    df = snapshots[last_month]
    assert df["employee_id"].n_unique() == df.height


def test_deterministic_across_runs(department_df, store_df, snapshots):
    other = employee.generate(rng_for("employee"), department_df, store_df)
    assert other.keys() == snapshots.keys()
    for month in snapshots:
        assert snapshots[month].equals(other[month])
