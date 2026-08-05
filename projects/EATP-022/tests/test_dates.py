"""Unit tests for src/agent/parser/dates.py -- pure date arithmetic, no
warehouse needed. TODAY is 2025-12-31 (docs/business/parameters.md's
CURRENT_DATE_FOR_ANALYSIS), not the real calendar date.
"""

from __future__ import annotations

from datetime import date

from eatp022_src.agent.parser.dates import parse_period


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


def test_spanish_last_quarter():
    period = parse_period("¿y el trimestre pasado?")
    assert period.start == date(2025, 7, 1)
    assert period.end == date(2025, 9, 30)
