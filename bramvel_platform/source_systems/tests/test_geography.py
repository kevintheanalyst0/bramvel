from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import geography


def test_one_row_per_country():
    df = geography.generate()
    assert df.height == len(parameters.COUNTRIES)


def test_store_counts_sum_to_total():
    df = geography.generate()
    assert df["store_count"].sum() == parameters.TOTAL_STORES


def test_columns():
    df = geography.generate()
    assert set(df.columns) == {
        "country_code",
        "country_name",
        "currency_code",
        "store_count",
        "market_entry_year",
    }
