"""Unit tests for src/holidays.py -- pure date arithmetic, no warehouse needed."""

from __future__ import annotations

from datetime import date, timedelta

from eatp021_src import holidays


def test_easter_sunday_matches_known_dates():
    # Independently verifiable canonical Easter Sundays.
    assert holidays.easter_sunday(2021) == date(2021, 4, 4)
    assert holidays.easter_sunday(2023) == date(2023, 4, 9)
    assert holidays.easter_sunday(2024) == date(2024, 3, 31)
    assert holidays.easter_sunday(2025) == date(2025, 4, 20)
    assert holidays.easter_sunday(2026) == date(2026, 4, 5)


def test_new_year_and_christmas_are_holidays_everywhere():
    for country in holidays.COUNTRY_CODES:
        assert holidays.is_holiday(date(2025, 1, 1), country)
        assert holidays.is_holiday(date(2025, 12, 25), country)


def test_good_friday_is_a_spain_holiday_but_not_a_fixed_date():
    good_friday_2025 = holidays.easter_sunday(2025) - timedelta(days=2)
    assert holidays.is_holiday(good_friday_2025, "ES")
    # An ordinary Wednesday the same week is not a holiday.
    assert not holidays.is_holiday(date(2025, 4, 16), "ES")


def test_mexico_floating_holidays_land_on_monday():
    # Constitution Day: first Monday of February.
    d = holidays.holidays_for_country(2025, "MX")
    feb_holiday = next(x for x in d if x.month == 2)
    assert feb_holiday.isoweekday() == 1
    assert feb_holiday.day <= 7


def test_unknown_country_raises():
    try:
        holidays.holidays_for_country(2025, "ZZ")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for unknown country_code")


def test_holiday_set_spans_the_requested_years():
    s = holidays.holiday_set(2024, 2025, "FR")
    assert date(2024, 7, 14) in s
    assert date(2025, 7, 14) in s
    assert date(2023, 7, 14) not in s
