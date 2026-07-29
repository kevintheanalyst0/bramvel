from datetime import date

from bramvel_platform.lib.dates import (
    date_range,
    fiscal_year,
    iso_week_end,
    iso_week_start,
    iso_year_week,
    same_period_last_year,
    year_month,
)


def test_fiscal_year_is_calendar_year():
    assert fiscal_year(date(2025, 3, 1)) == 2025


def test_year_month_format():
    assert year_month(date(2025, 1, 5)) == "202501"
    assert year_month(date(2025, 12, 31)) == "202512"


def test_iso_year_week_monday():
    # 2025-12-29 is a Monday, ISO week 1 of 2026.
    assert iso_year_week(date(2025, 12, 29)) == (2026, 1)


def test_iso_week_start_and_end():
    wednesday = date(2025, 7, 30)
    assert iso_week_start(wednesday) == date(2025, 7, 28)
    assert iso_week_end(wednesday) == date(2025, 8, 3)


def test_iso_week_start_is_idempotent_on_monday():
    monday = date(2025, 7, 28)
    assert iso_week_start(monday) == monday


def test_same_period_last_year():
    assert same_period_last_year(date(2025, 7, 28)) == date(2024, 7, 28)


def test_same_period_last_year_leap_day():
    assert same_period_last_year(date(2024, 2, 29)) == date(2023, 2, 28)


def test_date_range_is_inclusive():
    days = list(date_range(date(2025, 1, 1), date(2025, 1, 3)))
    assert days == [date(2025, 1, 1), date(2025, 1, 2), date(2025, 1, 3)]
