"""National public holiday calendar for Bramvel's 6 countries (ES, PT, FR,
MX, CO, CL) -- docs/business/parameters.md's Geography table.

**Implementation choice, not a business figure.** No document in docs/ lists
public holidays and no approved dependency in docs/governance/stack.md
provides one (adding a new package for this would need an ADR for a single
list of dates -- not justified here). The dates below are this project's own
research into each country's major *national* public holidays: fixed dates
plus the handful that move with Easter, computed with the standard
Anonymous Gregorian / Meeus-Jones-Butcher algorithm rather than hand-typed
per year. This is deliberately **not exhaustive**: regional/local holidays,
and Colombia's "Ley Emiliani" rule that moves many holidays to the following
Monday, are both left out -- what matters for a volume-forecasting feature
is "is this day structurally different from a normal trading day", not
100% legal precision for every jurisdiction.

Also see the module docstring's caveat in ../README.md's Limitations
section: `docs/engineering/synthetic-data.md` documents weekly and
Dec/Aug annual seasonality in the generator, but no per-day holiday effect
-- so this calendar gives the model a feature to learn from, it does not
mean a real dip is already sitting in the training data on these dates.
"""

from __future__ import annotations

from datetime import date, timedelta

COUNTRY_CODES = ("ES", "PT", "FR", "MX", "CO", "CL")


def easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = ((h + ell - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    """The n-th occurrence (1-indexed) of `weekday` (Monday=0) in a month."""
    d = date(year, month, 1)
    offset = (weekday - d.isoweekday() + 1) % 7
    return d + timedelta(days=offset + 7 * (n - 1))


def _fixed(year: int, month: int, day: int) -> date:
    return date(year, month, day)


def holidays_for_country(year: int, country_code: str) -> set[date]:
    """Major national public holidays observed in `country_code` in `year`."""
    if country_code not in COUNTRY_CODES:
        raise ValueError(f"Unknown country_code {country_code!r}. Expected one of {COUNTRY_CODES}.")

    easter = easter_sunday(year)
    good_friday = easter - timedelta(days=2)
    holy_thursday = easter - timedelta(days=3)
    easter_monday = easter + timedelta(days=1)
    ascension = easter + timedelta(days=39)
    whit_monday = easter + timedelta(days=50)

    if country_code == "ES":
        return {
            _fixed(year, 1, 1),
            _fixed(year, 1, 6),
            good_friday,
            _fixed(year, 5, 1),
            _fixed(year, 8, 15),
            _fixed(year, 10, 12),
            _fixed(year, 11, 1),
            _fixed(year, 12, 6),
            _fixed(year, 12, 8),
            _fixed(year, 12, 25),
        }
    if country_code == "PT":
        return {
            _fixed(year, 1, 1),
            good_friday,
            easter,
            _fixed(year, 4, 25),
            _fixed(year, 5, 1),
            _fixed(year, 6, 10),
            _fixed(year, 8, 15),
            _fixed(year, 10, 5),
            _fixed(year, 11, 1),
            _fixed(year, 12, 1),
            _fixed(year, 12, 8),
            _fixed(year, 12, 25),
        }
    if country_code == "FR":
        return {
            _fixed(year, 1, 1),
            easter_monday,
            _fixed(year, 5, 1),
            _fixed(year, 5, 8),
            ascension,
            whit_monday,
            _fixed(year, 7, 14),
            _fixed(year, 8, 15),
            _fixed(year, 11, 1),
            _fixed(year, 11, 11),
            _fixed(year, 12, 25),
        }
    if country_code == "MX":
        return {
            _fixed(year, 1, 1),
            _nth_weekday_of_month(year, 2, weekday=0, n=1),  # Constitution Day
            _nth_weekday_of_month(year, 3, weekday=0, n=3),  # Benito Juarez
            _fixed(year, 5, 1),
            _fixed(year, 9, 16),
            _nth_weekday_of_month(year, 11, weekday=0, n=3),  # Revolution Day
            _fixed(year, 12, 25),
        }
    if country_code == "CO":
        return {
            _fixed(year, 1, 1),
            holy_thursday,
            good_friday,
            _fixed(year, 5, 1),
            _fixed(year, 7, 20),
            _fixed(year, 8, 7),
            _fixed(year, 12, 8),
            _fixed(year, 12, 25),
        }
    # CL
    return {
        _fixed(year, 1, 1),
        good_friday,
        good_friday - timedelta(days=1),  # Holy Saturday
        _fixed(year, 5, 1),
        _fixed(year, 5, 21),
        _fixed(year, 8, 15),
        _fixed(year, 9, 18),
        _fixed(year, 9, 19),
        _fixed(year, 11, 1),
        _fixed(year, 12, 8),
        _fixed(year, 12, 25),
    }


def is_holiday(d: date, country_code: str) -> bool:
    return d in holidays_for_country(d.year, country_code)


def holiday_set(start_year: int, end_year: int, country_code: str) -> set[date]:
    """Every holiday date for `country_code` across `start_year..end_year` inclusive."""
    out: set[date] = set()
    for y in range(start_year, end_year + 1):
        out |= holidays_for_country(y, country_code)
    return out
