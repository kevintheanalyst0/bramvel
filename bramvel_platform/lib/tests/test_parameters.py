import pytest

from bramvel_platform.lib import parameters


def test_countries_sum_to_total_stores():
    assert sum(c.stores for c in parameters.COUNTRIES) == parameters.TOTAL_STORES


def test_store_formats_sum_to_total_stores():
    total = parameters.STORES_HYPER + parameters.STORES_MARKET + parameters.STORES_EXPRESS
    assert total == parameters.TOTAL_STORES


def test_department_groups_sum_to_total():
    total = (
        parameters.DEPARTMENTS_CORPORATE
        + parameters.DEPARTMENTS_DISTRIBUTION_CENTRES
        + parameters.DEPARTMENTS_REGIONAL_WAREHOUSES
        + parameters.DEPARTMENTS_STORE_OPERATIONS
    )
    assert total == parameters.TOTAL_DEPARTMENTS


def test_categories_count_matches_declared_total():
    assert len(parameters.CATEGORIES) == 12


@pytest.mark.parametrize(
    ("name", "factor", "customers"),
    [
        ("test", 0.0001, 1_000),
        ("dev", 0.001, 15_000),
        ("demo", 0.01, 120_000),
        ("full", 1.0, 11_300_000),
    ],
)
def test_get_scale_profile(name, factor, customers):
    profile = parameters.get_scale_profile(name)
    assert profile.factor == factor
    assert profile.customers == customers


def test_get_scale_profile_unknown_raises():
    with pytest.raises(ValueError, match="Unknown scale profile"):
        parameters.get_scale_profile("staging")
