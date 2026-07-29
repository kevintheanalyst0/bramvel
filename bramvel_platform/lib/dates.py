"""Fiscal calendar, ISO weeks, and period comparison helpers.

Bramvel's fiscal year is the calendar year (1 January to 31 December).
Weeks follow ISO 8601: they start on Monday.
"""

from collections.abc import Iterator
from datetime import date, timedelta


def fiscal_year(d: date) -> int:
    """Bramvel's fiscal year is the calendar year."""
    return d.year


def year_month(d: date) -> str:
    """The `yyyymm` period key used in the raw data output contract."""
    return f"{d.year:04d}{d.month:02d}"


def iso_year_week(d: date) -> tuple[int, int]:
    """ISO (year, week) — weeks start Monday, per ISO 8601."""
    iso = d.isocalendar()
    return iso.year, iso.week


def iso_week_start(d: date) -> date:
    """The Monday of the ISO week containing `d`."""
    return d - timedelta(days=d.isoweekday() - 1)


def iso_week_end(d: date) -> date:
    """The Sunday of the ISO week containing `d`."""
    return iso_week_start(d) + timedelta(days=6)


def same_period_last_year(d: date) -> date:
    """The same calendar date one fiscal year earlier.

    29 February maps to 28 February in a non-leap prior year.
    """
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


def date_range(start: date, end: date) -> Iterator[date]:
    """Every date from `start` to `end`, inclusive."""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)
