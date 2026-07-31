from datetime import date

import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import customer
from bramvel_platform.source_systems.seeds import rng_for

pytestmark = pytest.mark.slow

_PROFILE_CUSTOMERS = parameters.get_scale_profile("test").customers


def test_one_snapshot_per_month_of_history(customer_generated):
    snapshots, _ = customer_generated
    assert len(snapshots) == 60


def test_final_month_reaches_documented_total_plus_duplicates(customer_generated):
    snapshots, conflicts = customer_generated
    last_month = max(snapshots)
    expected = _PROFILE_CUSTOMERS + conflicts.height
    assert snapshots[last_month].height == expected


def test_customer_count_grows_across_the_history(customer_generated):
    snapshots, _ = customer_generated
    assert snapshots[min(snapshots)].height < snapshots[max(snapshots)].height


def test_active_share_stays_near_documented_target(customer_generated):
    snapshots, _ = customer_generated
    for df in snapshots.values():
        assert abs(df["is_active"].mean() - 0.41) < 0.08


def test_duplicate_rate_matches_documented_figure(customer_generated):
    _, conflicts = customer_generated
    rate = conflicts.height / _PROFILE_CUSTOMERS
    assert abs(rate - 0.032) < 0.01


def test_every_conflict_customer_id_appears_in_final_snapshot(customer_generated):
    snapshots, conflicts = customer_generated
    last_month_ids = set(snapshots[max(snapshots)]["customer_id"].to_list())
    assert set(conflicts["source_customer_id"].to_list()) <= last_month_ids
    assert set(conflicts["canonical_customer_id"].to_list()) <= last_month_ids


def test_customer_ids_are_unique_within_a_month(customer_generated):
    snapshots, _ = customer_generated
    last_month = snapshots[max(snapshots)]
    assert last_month["customer_id"].n_unique() == last_month.height


def test_loyalty_tier_improves_with_tenure(customer_generated):
    snapshots, _ = customer_generated
    last_month = snapshots[max(snapshots)]
    long_tenured = last_month.filter(last_month["registration_date"] < date(2021, 6, 1))
    assert set(long_tenured["loyalty_tier"].unique().to_list()) <= {"Gold", "Platinum"}


def test_deterministic_across_runs(customer_generated):
    snapshots_a, conflicts_a = customer_generated
    snapshots_b, conflicts_b = customer.generate(rng_for("customer"), _PROFILE_CUSTOMERS)

    assert snapshots_a.keys() == snapshots_b.keys()
    for month in snapshots_a:
        assert snapshots_a[month].equals(snapshots_b[month])
    assert conflicts_a.equals(conflicts_b)
