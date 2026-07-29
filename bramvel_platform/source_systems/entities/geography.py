"""Geography reference data — one row per country Bramvel operates in.

Static across the full history: no scale profile, no monthly snapshots.
"""

import polars as pl

from bramvel_platform.lib import parameters


def generate() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "country_code": [c.code for c in parameters.COUNTRIES],
            "country_name": [c.name for c in parameters.COUNTRIES],
            "currency_code": [c.currency for c in parameters.COUNTRIES],
            "store_count": [c.stores for c in parameters.COUNTRIES],
            "market_entry_year": [c.entered for c in parameters.COUNTRIES],
        }
    )
