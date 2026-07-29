"""Department reference data.

Group totals come from docs/business/parameters.md (180, split 42/24/28/86).
The internal breakdown within each group — which function or which
country/format a department belongs to — is an implementation detail left
to the generator, not a business figure.
"""

import polars as pl

from bramvel_platform.lib import parameters

_DC_FUNCTIONS = ("Receiving", "Storage", "Dispatch")
_RW_FUNCTIONS = ("Receiving", "Distribution")
_STORE_FORMATS = ("hyper", "market", "express")
_CORPORATE_UNITS = (
    "Merchandising",
    "Supply Chain",
    "Finance",
    "Human Resources",
    "Technology",
    "Marketing",
)


def _corporate_rows() -> list[dict]:
    per_unit, remainder = divmod(parameters.DEPARTMENTS_CORPORATE, len(_CORPORATE_UNITS))
    rows = []
    seq = 0
    for i, unit in enumerate(_CORPORATE_UNITS):
        count = per_unit + (1 if i < remainder else 0)
        for _ in range(count):
            seq += 1
            rows.append(
                {
                    "department_id": f"CORP{seq:02d}",
                    "department_group": "corporate",
                    "department_name": f"{unit} ({seq})",
                    "country_code": None,
                    "store_format": None,
                }
            )
    return rows


def _location_rows(
    prefix: str, group: str, functions: tuple[str, ...], location_count: int
) -> list[dict]:
    rows = []
    seq = 0
    for location_num in range(1, location_count + 1):
        for fn in functions:
            seq += 1
            rows.append(
                {
                    "department_id": f"{prefix}{seq:03d}",
                    "department_group": group,
                    "department_name": f"{fn} — {prefix}{location_num:02d}",
                    "country_code": None,
                    "store_format": None,
                }
            )
    return rows


def _store_operations_rows() -> list[dict]:
    pairs = [(c.code, fmt) for c in parameters.COUNTRIES for fmt in _STORE_FORMATS]
    per_pair, remainder = divmod(parameters.DEPARTMENTS_STORE_OPERATIONS, len(pairs))

    rows = []
    seq = 0
    for i, (country_code, fmt) in enumerate(pairs):
        count = per_pair + (1 if i < remainder else 0)
        for n in range(1, count + 1):
            seq += 1
            rows.append(
                {
                    "department_id": f"STORE{seq:03d}",
                    "department_group": "store_operations",
                    "department_name": f"Store Operations — {country_code} {fmt} ({n})",
                    "country_code": country_code,
                    "store_format": fmt,
                }
            )
    return rows


def generate() -> pl.DataFrame:
    rows = (
        _corporate_rows()
        + _location_rows(
            "DC", "distribution_centre", _DC_FUNCTIONS, parameters.DISTRIBUTION_CENTRES
        )
        + _location_rows("RW", "regional_warehouse", _RW_FUNCTIONS, parameters.REGIONAL_WAREHOUSES)
        + _store_operations_rows()
    )
    return pl.DataFrame(rows)
