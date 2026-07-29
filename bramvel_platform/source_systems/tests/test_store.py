import polars as pl

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import store
from bramvel_platform.source_systems.seeds import rng_for


def _counts_by(df: pl.DataFrame, column: str) -> dict:
    counts = df.group_by(column).len()
    return dict(zip(counts[column].to_list(), counts["len"].to_list(), strict=True))


def test_total_rows_matches_total_stores():
    df = store.generate(rng_for("store"))
    assert df.height == parameters.TOTAL_STORES


def test_format_totals_match_national_figures():
    df = store.generate(rng_for("store"))
    counts = _counts_by(df, "store_format")
    assert counts["hyper"] == parameters.STORES_HYPER
    assert counts["market"] == parameters.STORES_MARKET
    assert counts["express"] == parameters.STORES_EXPRESS


def test_per_country_totals_match_geography():
    df = store.generate(rng_for("store"))
    counts = _counts_by(df, "country_code")
    for country in parameters.COUNTRIES:
        assert counts[country.code] == country.stores


def test_opened_year_within_bounds():
    df = store.generate(rng_for("store"))
    entered_by_country = {c.code: c.entered for c in parameters.COUNTRIES}
    for row in df.iter_rows(named=True):
        assert entered_by_country[row["country_code"]] <= row["opened_year"] <= 2020


def test_store_ids_are_unique():
    df = store.generate(rng_for("store"))
    assert df["store_id"].n_unique() == df.height


def test_deterministic_across_runs():
    a = store.generate(rng_for("store"))
    b = store.generate(rng_for("store"))
    assert a.equals(b)
