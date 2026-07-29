"""Currency reference data — one row per currency Bramvel transacts in.

Static across the full history: no scale profile, no monthly snapshots.
ISO currency names are real-world reference facts, not Bramvel business
figures, so they are not sourced from docs/business/parameters.md.
"""

import polars as pl

from bramvel_platform.lib import parameters

_CURRENCY_NAMES = {
    "EUR": "Euro",
    "MXN": "Mexican Peso",
    "COP": "Colombian Peso",
    "CLP": "Chilean Peso",
}


def generate() -> pl.DataFrame:
    codes = sorted({c.currency for c in parameters.COUNTRIES})
    return pl.DataFrame(
        {
            "currency_code": codes,
            "currency_name": [_CURRENCY_NAMES[code] for code in codes],
            "is_reporting_currency": [code == parameters.REPORTING_CURRENCY for code in codes],
        }
    )
