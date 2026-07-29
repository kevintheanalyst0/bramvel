from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import supplier
from bramvel_platform.source_systems.seeds import rng_for


def test_row_count_matches_active_suppliers():
    df = supplier.generate(rng_for("supplier"))
    assert df.height == parameters.ACTIVE_SUPPLIERS


def test_otif_rate_within_plausible_bounds():
    df = supplier.generate(rng_for("supplier"))
    assert df["otif_rate"].min() >= 0.40
    assert df["otif_rate"].max() <= 0.999


def test_supplier_ids_are_unique():
    df = supplier.generate(rng_for("supplier"))
    assert df["supplier_id"].n_unique() == df.height


def test_deterministic_across_runs():
    a = supplier.generate(rng_for("supplier"))
    b = supplier.generate(rng_for("supplier"))
    assert a.equals(b)
