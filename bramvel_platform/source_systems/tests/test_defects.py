import numpy as np
import polars as pl

from bramvel_platform.source_systems.patterns.defects import (
    inconsistent_address_format,
    null_non_critical,
)


def test_inconsistent_address_format_rate_one_changes_every_row():
    df = pl.DataFrame({"address": ["123 Main Street, Springfield"] * 20})
    rng = np.random.default_rng(1)
    result = inconsistent_address_format(df, "address", rng, rate=1.0)
    assert (result["address"] != df["address"]).all()


def test_inconsistent_address_format_rate_zero_changes_nothing():
    df = pl.DataFrame({"address": ["123 Main Street, Springfield"] * 20})
    rng = np.random.default_rng(1)
    result = inconsistent_address_format(df, "address", rng, rate=0.0)
    assert result["address"].to_list() == df["address"].to_list()


def test_null_non_critical_rate_one_nulls_every_row():
    df = pl.DataFrame({"description": ["a", "b", "c"] * 10})
    rng = np.random.default_rng(2)
    result = null_non_critical(df, ["description"], rng, rate=1.0)
    assert result["description"].null_count() == df.height


def test_null_non_critical_rate_zero_nulls_nothing():
    df = pl.DataFrame({"description": ["a", "b", "c"] * 10})
    rng = np.random.default_rng(2)
    result = null_non_critical(df, ["description"], rng, rate=0.0)
    assert result["description"].null_count() == 0
