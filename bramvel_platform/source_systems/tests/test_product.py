import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import product
from bramvel_platform.source_systems.seeds import rng_for

pytestmark = pytest.mark.slow


def test_one_snapshot_per_month_of_history(product_generated):
    snapshots, _ = product_generated
    assert len(snapshots) == 60


def test_active_count_stays_near_documented_target(product_generated):
    snapshots, _ = product_generated
    last_month = max(snapshots)
    count = snapshots[last_month].height
    assert abs(count - parameters.ACTIVE_SKUS) / parameters.ACTIVE_SKUS < 0.05


def test_brand_count_within_documented_total(product_generated):
    snapshots, _ = product_generated
    brands = set()
    for df in snapshots.values():
        brands.update(df["brand_name"].unique().to_list())
    assert len(brands) <= parameters.BRANDS


def test_categories_are_all_documented(product_generated):
    snapshots, _ = product_generated
    last_month = max(snapshots)
    assert set(snapshots[last_month]["category"].unique().to_list()) <= set(parameters.CATEGORIES)


def test_conflicts_have_true_and_observed_categories_differing(product_generated):
    _, conflicts = product_generated
    assert (conflicts["true_category"] != conflicts["observed_category"]).all()


def test_conflicts_are_a_small_minority(product_generated):
    snapshots, conflicts = product_generated
    last_month_count = snapshots[max(snapshots)].height
    assert 0 < conflicts.height < last_month_count * 0.05


def test_deterministic_across_runs(product_generated):
    snapshots_a, conflicts_a = product_generated
    snapshots_b, conflicts_b = product.generate(rng_for("product"))

    assert snapshots_a.keys() == snapshots_b.keys()
    for month in snapshots_a:
        assert snapshots_a[month].equals(snapshots_b[month])
    assert conflicts_a.equals(conflicts_b)
