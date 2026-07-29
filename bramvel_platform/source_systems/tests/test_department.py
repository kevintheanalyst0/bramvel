from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import department


def _counts_by(df, column):
    counts = df.group_by(column).len()
    return dict(zip(counts[column].to_list(), counts["len"].to_list(), strict=True))


def test_total_rows_matches_documented_total():
    df = department.generate()
    assert df.height == parameters.TOTAL_DEPARTMENTS


def test_group_totals_match_documented_figures():
    df = department.generate()
    counts = _counts_by(df, "department_group")
    assert counts["corporate"] == parameters.DEPARTMENTS_CORPORATE
    assert counts["distribution_centre"] == parameters.DEPARTMENTS_DISTRIBUTION_CENTRES
    assert counts["regional_warehouse"] == parameters.DEPARTMENTS_REGIONAL_WAREHOUSES
    assert counts["store_operations"] == parameters.DEPARTMENTS_STORE_OPERATIONS


def test_department_ids_are_unique():
    df = department.generate()
    assert df["department_id"].n_unique() == df.height


def test_deterministic():
    a = department.generate()
    b = department.generate()
    assert a.equals(b)
