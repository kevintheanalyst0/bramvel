"""Calendar reference data spanning the full data history.

Static across the full history: no scale profile, no monthly snapshots.
"""

import polars as pl

from bramvel_platform.lib import parameters
from bramvel_platform.lib.dates import date_range, fiscal_year, iso_year_week

_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def generate() -> pl.DataFrame:
    rows = []
    for d in date_range(parameters.HISTORY_START, parameters.HISTORY_END):
        iso_year, iso_week = iso_year_week(d)
        day_of_week_iso = d.isoweekday()
        rows.append(
            {
                "date_key": d.year * 10_000 + d.month * 100 + d.day,
                "date": d,
                "year": d.year,
                "quarter": (d.month - 1) // 3 + 1,
                "month": d.month,
                "month_name": _MONTH_NAMES[d.month - 1],
                "day": d.day,
                "day_of_week_iso": day_of_week_iso,
                "day_name": _DAY_NAMES[day_of_week_iso - 1],
                "is_weekend": day_of_week_iso >= 6,
                "iso_year": iso_year,
                "iso_week": iso_week,
                "fiscal_year": fiscal_year(d),
            }
        )
    return pl.DataFrame(rows)
