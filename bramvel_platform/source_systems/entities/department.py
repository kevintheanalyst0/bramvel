"""Department reference data.

Group totals come from docs/business/parameters.md (180, split 42/24/28/86).
The internal breakdown within each group — which function, which physical
warehouse, or which country/format a department belongs to — is an
implementation detail left to the generator, not a business figure.

Distribution-centre and regional-warehouse departments are linked to a real
`warehouse_id` from warehouse.py, not just a name string, so employee.py can
assign staff to an actual location.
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
                    "warehouse_id": None,
                }
            )
    return rows


def _warehouse_location_rows(
    prefix: str, group: str, functions: tuple[str, ...], warehouse_ids: list[str]
) -> list[dict]:
    rows = []
    seq = 0
    for warehouse_id in warehouse_ids:
        for fn in functions:
            seq += 1
            rows.append(
                {
                    "department_id": f"{prefix}{seq:03d}",
                    "department_group": group,
                    "department_name": f"{fn} — {warehouse_id}",
                    "country_code": None,
                    "store_format": None,
                    "warehouse_id": warehouse_id,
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
                    "warehouse_id": None,
                }
            )
    return rows


def generate(warehouse_df: pl.DataFrame) -> pl.DataFrame:
    dc_ids = warehouse_df.filter(pl.col("warehouse_type") == "distribution_centre")[
        "warehouse_id"
    ].to_list()
    rw_ids = warehouse_df.filter(pl.col("warehouse_type") == "regional_warehouse")[
        "warehouse_id"
    ].to_list()

    rows = (
        _corporate_rows()
        + _warehouse_location_rows("DC", "distribution_centre", _DC_FUNCTIONS, dc_ids)
        + _warehouse_location_rows("RW", "regional_warehouse", _RW_FUNCTIONS, rw_ids)
        + _store_operations_rows()
    )
    return pl.DataFrame(rows)
