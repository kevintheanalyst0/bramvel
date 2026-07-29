"""Store network reference data — one row per physical store.

Static across the full history: every country entered before the data
history begins (2021-01-01), so the network neither grows nor shrinks within
the generated window (docs/business/parameters.md).

Format mix per country is not documented — only national totals per country
and per format. Allocated by largest-remainder rounding so both the
per-country and per-format totals match exactly; an implementation detail,
not a business figure.
"""

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_FORMAT_TOTALS = {
    "hyper": parameters.STORES_HYPER,
    "market": parameters.STORES_MARKET,
    "express": parameters.STORES_EXPRESS,
}


def _largest_remainder(shares: list[float], total: int) -> list[int]:
    floors = [int(s) for s in shares]
    remainder = total - sum(floors)
    order = sorted(range(len(shares)), key=lambda i: shares[i] - floors[i], reverse=True)
    for i in order[:remainder]:
        floors[i] += 1
    return floors


def _allocate_formats_by_country() -> dict[str, dict[str, int]]:
    countries = parameters.COUNTRIES
    format_names = list(_FORMAT_TOTALS)
    buffer_format = format_names[-1]
    format_share = {fmt: total / parameters.TOTAL_STORES for fmt, total in _FORMAT_TOTALS.items()}

    # Round within each country against its own total, so every country's
    # row sum is exact by construction.
    allocation = {}
    for country in countries:
        shares = [country.stores * format_share[fmt] for fmt in format_names]
        counts = _largest_remainder(shares, country.stores)
        allocation[country.code] = dict(zip(format_names, counts, strict=True))

    # Independent per-country rounding can still leave national format
    # totals off by a handful of stores. Fix every format except the last by
    # trading stores against it within a single country — that preserves the
    # country's own total. The last format then matches automatically,
    # since the grand total is conserved throughout.
    for fmt in format_names[:-1]:
        delta = _FORMAT_TOTALS[fmt] - sum(allocation[c.code][fmt] for c in countries)
        i = 0
        while delta != 0:
            code = countries[i % len(countries)].code
            if delta > 0 and allocation[code][buffer_format] > 0:
                allocation[code][buffer_format] -= 1
                allocation[code][fmt] += 1
                delta -= 1
            elif delta < 0 and allocation[code][fmt] > 0:
                allocation[code][fmt] -= 1
                allocation[code][buffer_format] += 1
                delta += 1
            i += 1

    return allocation


def generate(rng: np.random.Generator) -> pl.DataFrame:
    allocation = _allocate_formats_by_country()

    rows = []
    for country in parameters.COUNTRIES:
        seq = 0
        for fmt, count in allocation[country.code].items():
            for _ in range(count):
                seq += 1
                opened_year = int(rng.integers(country.entered, 2021))
                rows.append(
                    {
                        "store_id": f"{country.code}{seq:03d}",
                        "store_format": fmt,
                        "country_code": country.code,
                        "opened_year": opened_year,
                    }
                )
    return pl.DataFrame(rows)
