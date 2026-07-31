from datetime import date

import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import employee
from bramvel_platform.source_systems.seeds import rng_for

pytestmark = pytest.mark.slow


def test_one_snapshot_per_month_of_history(employee_snapshots):
    assert len(employee_snapshots) == 60


def test_opening_headcount_matches_documented_total(employee_snapshots):
    opening_month = min(employee_snapshots)
    assert employee_snapshots[opening_month].height == parameters.EMPLOYEES


def test_headcount_stays_close_to_documented_total(employee_snapshots):
    for df in employee_snapshots.values():
        assert abs(df.height - parameters.EMPLOYEES) / parameters.EMPLOYEES < 0.10


def test_november_headcount_is_seasonally_inflated(employee_snapshots):
    for year in range(2021, 2026):
        october = employee_snapshots[date(year, 10, 1)].height
        november = employee_snapshots[date(year, 11, 1)].height
        assert november > october


def test_january_headcount_drops_back_after_season(employee_snapshots):
    for year in range(2022, 2026):
        december = employee_snapshots[date(year - 1, 12, 1)].height
        january = employee_snapshots[date(year, 1, 1)].height
        assert january < december


def test_employee_ids_are_unique_within_a_month(employee_snapshots):
    last_month = max(employee_snapshots)
    df = employee_snapshots[last_month]
    assert df["employee_id"].n_unique() == df.height


def test_deterministic_across_runs(department_df, store_df, employee_snapshots):
    other = employee.generate(rng_for("employee"), department_df, store_df)
    assert other.keys() == employee_snapshots.keys()
    for month in employee_snapshots:
        assert employee_snapshots[month].equals(other[month])
