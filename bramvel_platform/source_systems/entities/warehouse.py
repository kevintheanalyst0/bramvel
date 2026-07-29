"""Distribution centre and regional warehouse reference data.

Static across the full history, like the store network. No per-country
breakdown is documented, so warehouses are allocated proportionally to
store_count via largest-remainder rounding — an implementation detail, not
a business figure.
"""

import polars as pl

from bramvel_platform.lib import parameters
from bramvel_platform.lib.allocation import largest_remainder

_TYPE_TOTALS = {
    "distribution_centre": parameters.DISTRIBUTION_CENTRES,
    "regional_warehouse": parameters.REGIONAL_WAREHOUSES,
}
_PREFIXES = {
    "distribution_centre": "DC",
    "regional_warehouse": "RW",
}


def _allocate_by_country(total: int) -> dict[str, int]:
    countries = parameters.COUNTRIES
    shares = [c.stores * total / parameters.TOTAL_STORES for c in countries]
    counts = largest_remainder(shares, total)
    return {c.code: n for c, n in zip(countries, counts, strict=True)}


def generate() -> pl.DataFrame:
    rows = []
    for warehouse_type, total in _TYPE_TOTALS.items():
        allocation = _allocate_by_country(total)
        prefix = _PREFIXES[warehouse_type]
        seq = 0
        for country in parameters.COUNTRIES:
            for _ in range(allocation[country.code]):
                seq += 1
                rows.append(
                    {
                        "warehouse_id": f"{prefix}{seq:02d}",
                        "warehouse_type": warehouse_type,
                        "country_code": country.code,
                    }
                )
    return pl.DataFrame(rows)
