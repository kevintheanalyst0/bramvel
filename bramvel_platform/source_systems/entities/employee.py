"""Employee master data — monthly snapshots of the active workforce.

Master-with-monthly-snapshot class, at full cardinality regardless of scale
profile (docs/domains/human-resources.md: "generated at full cardinality
... because 31,400 rows per month is small"). Position and grade are Type 2
attributes of dim_employee, so the monthly snapshot is what lets EATP-001
reconstruct that history.

Turnover rates, department headcount shares, position/salary bands and the
seasonal hiring uplift are implementation choices, not documented business
figures — docs/business/parameters.md gives only the total headcount (31,400)
and docs/domains/human-resources.md names Turnover Rate % as a metric without
a value. Rates below were set with Kevin: ~22%/year store operations,
~10%/year distribution/regional warehouse, ~6%/year corporate, plus a
seasonal November-December uplift in store operations that unwinds in
January (docs/domains/human-resources.md: "December headcount is
structurally inflated").
"""

from datetime import date

import numpy as np
import polars as pl
from faker import Faker

from bramvel_platform.lib import parameters
from bramvel_platform.lib.allocation import largest_remainder

_GROUP_SHARES = {
    "corporate": 0.15,
    "distribution_centre": 0.09,
    "regional_warehouse": 0.06,
    "store_operations": 0.70,
}
_ANNUAL_TURNOVER_BY_GROUP = {
    "corporate": 0.06,
    "distribution_centre": 0.10,
    "regional_warehouse": 0.10,
    "store_operations": 0.22,
}
_SEASONAL_UPLIFT_SHARE = 0.08  # extra store-ops headcount hired every November
_SEASONAL_HIRE_MONTH = 11
_SEASONAL_LEAVE_MONTH = 1

# (position, (min_salary_eur, max_salary_eur)), most senior last.
_POSITIONS_BY_GROUP = {
    "corporate": (
        ("Analyst", (26_000, 34_000)),
        ("Specialist", (30_000, 40_000)),
        ("Manager", (40_000, 55_000)),
        ("Director", (55_000, 85_000)),
    ),
    "distribution_centre": (
        ("Warehouse Operative", (19_000, 24_000)),
        ("Team Leader", (23_000, 28_000)),
        ("Warehouse Supervisor", (27_000, 33_000)),
        ("Warehouse Manager", (35_000, 48_000)),
    ),
    "regional_warehouse": (
        ("Warehouse Operative", (19_000, 24_000)),
        ("Team Leader", (23_000, 28_000)),
        ("Warehouse Supervisor", (27_000, 33_000)),
        ("Warehouse Manager", (35_000, 48_000)),
    ),
    "store_operations": (
        ("Store Associate", (18_000, 22_000)),
        ("Senior Associate", (20_000, 25_000)),
        ("Shift Supervisor", (24_000, 30_000)),
        ("Store Manager", (32_000, 45_000)),
    ),
}
_POSITION_WEIGHTS = (0.55, 0.25, 0.15, 0.05)  # entry-heavy pyramid, same shape every group

_PART_TIME_SHARE_BY_GROUP = {
    "corporate": 0.02,
    "distribution_centre": 0.10,
    "regional_warehouse": 0.10,
    "store_operations": 0.35,
}


def _months(start: date, end: date) -> list[date]:
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(date(year, month, 1))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


def _target_headcount_by_department(
    department_df: pl.DataFrame, store_df: pl.DataFrame
) -> dict[str, int]:
    groups = list(_GROUP_SHARES)
    group_totals = dict(
        zip(
            groups,
            largest_remainder(
                [parameters.EMPLOYEES * _GROUP_SHARES[g] for g in groups], parameters.EMPLOYEES
            ),
            strict=True,
        )
    )

    targets: dict[str, int] = {}

    for group in ("corporate", "distribution_centre", "regional_warehouse"):
        ids = department_df.filter(pl.col("department_group") == group)["department_id"].to_list()
        even_share = group_totals[group] / len(ids)
        counts = largest_remainder([even_share] * len(ids), group_totals[group])
        for dept_id, n in zip(ids, counts, strict=True):
            targets[dept_id] = n

    store_dept_df = department_df.filter(pl.col("department_group") == "store_operations")
    store_counts = store_df.group_by(["country_code", "store_format"]).len()
    stores_per_pair = {
        (row["country_code"], row["store_format"]): row["len"]
        for row in store_counts.iter_rows(named=True)
    }
    pairs = sorted(
        {(r["country_code"], r["store_format"]) for r in store_dept_df.iter_rows(named=True)}
    )
    pair_weights = [stores_per_pair.get(p, 0) for p in pairs]
    pair_shares = [w * group_totals["store_operations"] / sum(pair_weights) for w in pair_weights]
    pair_totals = dict(
        zip(pairs, largest_remainder(pair_shares, group_totals["store_operations"]), strict=True)
    )

    for pair in pairs:
        dept_ids = [
            r["department_id"]
            for r in store_dept_df.iter_rows(named=True)
            if (r["country_code"], r["store_format"]) == pair
        ]
        even_share = pair_totals[pair] / len(dept_ids)
        counts = largest_remainder([even_share] * len(dept_ids), pair_totals[pair])
        for dept_id, n in zip(dept_ids, counts, strict=True):
            targets[dept_id] = n

    return targets


def generate(
    rng: np.random.Generator,
    department_df: pl.DataFrame,
    store_df: pl.DataFrame,
) -> dict[date, pl.DataFrame]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    monthly_turnover = {g: r / 12 for g, r in _ANNUAL_TURNOVER_BY_GROUP.items()}
    targets = _target_headcount_by_department(department_df, store_df)
    department_group_by_id = dict(
        zip(
            department_df["department_id"].to_list(),
            department_df["department_group"].to_list(),
            strict=True,
        )
    )

    fake = Faker()
    fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    employees: dict[str, dict] = {}
    active_by_department: dict[str, list[str]] = {dept_id: [] for dept_id in targets}
    next_seq = 1

    def _hire(department_id: str, group: str, month_index: int, is_seasonal: bool) -> str:
        nonlocal next_seq
        employee_id = f"EMP{next_seq:07d}"
        next_seq += 1

        position_index = (
            rng.choice(len(_POSITIONS_BY_GROUP[group]), p=_POSITION_WEIGHTS)
            if not is_seasonal
            else 0
        )
        position, (low, high) = _POSITIONS_BY_GROUP[group][position_index]
        employment_type = (
            "seasonal"
            if is_seasonal
            else ("part_time" if rng.random() < _PART_TIME_SHARE_BY_GROUP[group] else "full_time")
        )

        employees[employee_id] = {
            "employee_name": fake.name(),
            "department_id": department_id,
            "department_group": group,
            "position": position,
            "employment_type": employment_type,
            "base_salary_eur": round(float(rng.uniform(low, high)), 2),
            "hire_month_index": month_index,
            "is_seasonal": is_seasonal,
        }
        active_by_department[department_id].append(employee_id)
        return employee_id

    for department_id, target in targets.items():
        group = department_group_by_id[department_id]
        for _ in range(target):
            _hire(department_id, group, 0, is_seasonal=False)

    snapshots: dict[date, pl.DataFrame] = {}
    for month_index, month in enumerate(months):
        calendar_month = month.month

        if month_index > 0:
            if calendar_month == _SEASONAL_LEAVE_MONTH:
                for department_id, active_ids in active_by_department.items():
                    active_by_department[department_id] = [
                        eid for eid in active_ids if not employees[eid]["is_seasonal"]
                    ]

            for department_id, active_ids in active_by_department.items():
                group = department_group_by_id[department_id]
                rate = monthly_turnover[group]
                leave_n = round(len(active_ids) * rate)
                if leave_n:
                    positions = rng.choice(len(active_ids), size=leave_n, replace=False)
                    leaving = {active_ids[p] for p in positions}
                    active_by_department[department_id] = [
                        eid for eid in active_ids if eid not in leaving
                    ]
                    for _ in leaving:
                        _hire(department_id, group, month_index, is_seasonal=False)

            if calendar_month == _SEASONAL_HIRE_MONTH:
                store_dept_ids = [
                    d for d, g in department_group_by_id.items() if g == "store_operations"
                ]
                for department_id in store_dept_ids:
                    uplift = round(
                        len(active_by_department[department_id]) * _SEASONAL_UPLIFT_SHARE
                    )
                    for _ in range(uplift):
                        _hire(department_id, "store_operations", month_index, is_seasonal=True)

        rows = [
            {
                "employee_id": eid,
                "employee_name": employees[eid]["employee_name"],
                "department_id": department_id,
                "position": employees[eid]["position"],
                "employment_type": employees[eid]["employment_type"],
                "base_salary_eur": employees[eid]["base_salary_eur"],
            }
            for department_id, active_ids in active_by_department.items()
            for eid in active_ids
        ]
        snapshots[month] = pl.DataFrame(
            rows,
            schema={
                "employee_id": pl.Utf8,
                "employee_name": pl.Utf8,
                "department_id": pl.Utf8,
                "position": pl.Utf8,
                "employment_type": pl.Utf8,
                "base_salary_eur": pl.Float64,
            },
        )

    return snapshots
