from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import currency


def test_one_row_per_unique_currency():
    df = currency.generate()
    expected = {c.currency for c in parameters.COUNTRIES}
    assert set(df["currency_code"]) == expected


def test_only_eur_is_reporting_currency():
    df = currency.generate()
    reporting = df.filter(df["is_reporting_currency"])
    assert reporting["currency_code"].to_list() == ["EUR"]
