"""Unit tests for src/parser/dates.py -- pure date arithmetic, no warehouse
needed. TODAY is 2025-12-31 (docs/business/parameters.md's
CURRENT_DATE_FOR_ANALYSIS), not the real calendar date.
"""

from __future__ import annotations

from datetime import date

from eatp024_src.parser.dates import parse_period


def test_no_period_phrase_returns_none():
    assert parse_period("What is our gross margin?") is None


def test_last_quarter_is_q3_2025():
    period = parse_period("What were sales last quarter?")
    assert period.start == date(2025, 7, 1)
    assert period.end == date(2025, 9, 30)
    assert period.label == "Q3 2025"


def test_this_year_is_full_2025():
    period = parse_period("Gross margin this year")
    assert period.start == date(2025, 1, 1)
    assert period.end == date(2025, 12, 31)


def test_last_month_is_november_2025():
    period = parse_period("Net sales last month")
    assert period.start == date(2025, 11, 1)
    assert period.end == date(2025, 11, 30)


def test_year_to_date_spanish():
    period = parse_period("ingresos en lo que va del año")
    assert period.start == date(2025, 1, 1)
    assert period.end == date(2025, 12, 31)
    assert period.label == "year to date"


def test_last_n_days():
    period = parse_period("sales in the last 90 days")
    assert period.start == date(2025, 10, 3)
    assert period.end == date(2025, 12, 31)


def test_explicit_quarter_and_year():
    period = parse_period("revenue in Q1 2024")
    assert period.start == date(2024, 1, 1)
    assert period.end == date(2024, 3, 31)


def test_spanish_ordinal_quarter():
    period = parse_period("ventas en el segundo trimestre de 2023")
    assert period.start == date(2023, 4, 1)
    assert period.end == date(2023, 6, 30)


def test_bare_year():
    period = parse_period("net sales in 2022")
    assert period.start == date(2022, 1, 1)
    assert period.end == date(2022, 12, 31)
