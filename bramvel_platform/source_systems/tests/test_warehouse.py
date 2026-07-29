from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import warehouse


def _counts_by(df, column):
    counts = df.group_by(column).len()
    return dict(zip(counts[column].to_list(), counts["len"].to_list(), strict=True))


def test_total_rows_matches_documented_totals():
    df = warehouse.generate()
    assert df.height == parameters.DISTRIBUTION_CENTRES + parameters.REGIONAL_WAREHOUSES


def test_type_totals_match_documented_figures():
    df = warehouse.generate()
    counts = _counts_by(df, "warehouse_type")
    assert counts["distribution_centre"] == parameters.DISTRIBUTION_CENTRES
    assert counts["regional_warehouse"] == parameters.REGIONAL_WAREHOUSES


def test_warehouse_ids_are_unique():
    df = warehouse.generate()
    assert df["warehouse_id"].n_unique() == df.height


def test_deterministic_across_runs():
    a = warehouse.generate()
    b = warehouse.generate()
    assert a.equals(b)
