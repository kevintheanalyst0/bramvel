from datetime import date

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import date_dim


def test_row_count_matches_full_history():
    df = date_dim.generate()
    expected_days = (parameters.HISTORY_END - parameters.HISTORY_START).days + 1
    assert df.height == expected_days


def test_known_saturday_is_weekend():
    df = date_dim.generate()
    row = df.filter(df["date"] == date(2025, 7, 26)).row(0, named=True)
    assert row["day_name"] == "Saturday"
    assert row["is_weekend"] is True


def test_known_wednesday_is_not_weekend():
    df = date_dim.generate()
    row = df.filter(df["date"] == date(2025, 7, 30)).row(0, named=True)
    assert row["day_name"] == "Wednesday"
    assert row["is_weekend"] is False


def test_fiscal_year_equals_calendar_year():
    df = date_dim.generate()
    assert (df["year"] == df["fiscal_year"]).all()


def test_iso_week_of_last_monday_of_2025():
    df = date_dim.generate()
    row = df.filter(df["date"] == date(2025, 12, 29)).row(0, named=True)
    assert (row["iso_year"], row["iso_week"]) == (2026, 1)
