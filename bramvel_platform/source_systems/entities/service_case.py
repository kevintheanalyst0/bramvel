"""service_case — one row per customer service case, transactional and
append-only.

docs/domains/customer-service.md fixes the case types (DELIVERY,
PRODUCT_QUALITY, RETURN, BILLING, LOYALTY, OTHER) and two known-issue rates
applied directly: case-to-transaction linkage succeeds in ~71% of cases
(the rest carry no related_transaction_id), and satisfaction is captured
on ~22% of closed cases, self-selected toward extremes (modelled as a
bimodal 1-or-5 draw rather than a uniform 1-5).

Cases are batched by the case's own opened month. A case is built two ways:
71% sample an actual sales_transaction (inheriting its customer_id and
date, if identified); the remaining 29% are standalone (no
related_transaction_id), matching the documented linkage rate exactly
rather than approximating it.

Bramvel's department structure (department.py, stage 2) has no dedicated
Customer Service unit, so `handling_employee_id` is drawn from the general
corporate workforce as a stand-in — an acknowledged simplification, not a
retroactive change to an already-built stage.

Case volume (no documented rate — "Cases per 1,000 Transactions" is a
named metric with no value given), resolution-time distribution, case-type
weights, and channel weights have no documented figure behind them and are
implementation choices.
"""

from datetime import date, datetime, time, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_CASE_OPEN_RATE_OF_TRANSACTIONS = 0.015
_LINKAGE_RATE = 0.71

_CASE_TYPES = ("DELIVERY", "PRODUCT_QUALITY", "RETURN", "BILLING", "LOYALTY", "OTHER")
_CASE_TYPE_WEIGHTS = (0.22, 0.18, 0.20, 0.15, 0.10, 0.15)

_CHANNELS = ("phone", "email", "app", "store")
_CHANNEL_WEIGHTS = (0.35, 0.30, 0.20, 0.15)

_RESOLUTION_HOURS_RANGE = (1, 240)
_STILL_OPEN_SHARE = 0.03
_REOPEN_SHARE = 0.06
_SATISFACTION_CAPTURE_RATE = 0.22
_SATISFACTION_LOW_SHARE = 0.5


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


def _month_end(month: date) -> date:
    next_month = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    return next_month - timedelta(days=1)


def _random_time(rng: np.random.Generator) -> time:
    return time(hour=int(rng.integers(0, 24)), minute=int(rng.integers(0, 60)))


def generate(
    rng: np.random.Generator,
    employee_snapshots: dict[date, pl.DataFrame],
    sales_transaction_batches: dict[date, pl.DataFrame],
) -> dict[date, pl.DataFrame]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    case_rows_by_month: dict[date, list[dict]] = {m: [] for m in months}
    next_seq = 1

    for month in months:
        txn = sales_transaction_batches[month].select(
            ["transaction_id", "customer_id", "transaction_date"]
        )
        n_txn = txn.height
        n_linked = round(n_txn * _CASE_OPEN_RATE_OF_TRANSACTIONS)
        n_unlinked = round(n_linked * (1 - _LINKAGE_RATE) / _LINKAGE_RATE) if n_linked else 0

        corporate_employees = (
            employee_snapshots[month]
            .filter(employee_snapshots[month]["department_id"].str.starts_with("CORP"))[
                "employee_id"
            ]
            .to_list()
        )

        cases = []
        if n_linked:
            sampled_idx = rng.choice(n_txn, size=n_linked, replace=False)
            sampled = txn[sampled_idx.tolist()]
            for row in sampled.iter_rows(named=True):
                cases.append(
                    {
                        "related_transaction_id": row["transaction_id"],
                        "customer_id": row["customer_id"],
                        "opened_date": row["transaction_date"],
                    }
                )
        days_in_month = (min(_month_end(month), parameters.HISTORY_END) - month).days + 1
        for _ in range(n_unlinked):
            day_offset = int(rng.integers(0, days_in_month))
            cases.append(
                {
                    "related_transaction_id": None,
                    "customer_id": None,
                    "opened_date": month + timedelta(days=day_offset),
                }
            )

        n = len(cases)
        if not n:
            case_rows_by_month[month] = []
            continue

        case_type_idx = rng.choice(len(_CASE_TYPES), size=n, p=_CASE_TYPE_WEIGHTS)
        channel_idx = rng.choice(len(_CHANNELS), size=n, p=_CHANNEL_WEIGHTS)
        is_still_open = rng.random(n) < _STILL_OPEN_SHARE
        resolution_hours = rng.integers(*_RESOLUTION_HOURS_RANGE, size=n)
        is_reopened = rng.random(n) < _REOPEN_SHARE
        reopen_count = np.where(is_reopened, rng.integers(1, 3, size=n), 0)
        is_satisfaction_captured = rng.random(n) < _SATISFACTION_CAPTURE_RATE
        is_low_satisfaction = rng.random(n) < _SATISFACTION_LOW_SHARE
        satisfaction_score = np.where(
            is_low_satisfaction, rng.integers(1, 3, size=n), rng.integers(4, 6, size=n)
        )
        handling_employee = (
            [corporate_employees[i] for i in rng.integers(0, len(corporate_employees), size=n)]
            if corporate_employees
            else [None] * n
        )

        for i, case in enumerate(cases):
            opened_at = datetime.combine(case["opened_date"], _random_time(rng))
            closed_at = None
            status = "OPEN"
            if not is_still_open[i]:
                closed_at = opened_at + timedelta(hours=int(resolution_hours[i]))
                if closed_at.date() > parameters.HISTORY_END:
                    closed_at = None
                else:
                    status = "CLOSED"

            case_rows_by_month[month].append(
                {
                    "case_id": f"CASE{next_seq:010d}",
                    "customer_id": case["customer_id"],
                    "related_transaction_id": case["related_transaction_id"],
                    "case_type": _CASE_TYPES[case_type_idx[i]],
                    "channel": _CHANNELS[channel_idx[i]],
                    "opened_at": opened_at,
                    "closed_at": closed_at,
                    "status": status,
                    "reopen_count": int(reopen_count[i]),
                    "handling_employee_id": handling_employee[i],
                    "satisfaction_score": int(satisfaction_score[i])
                    if is_satisfaction_captured[i] and closed_at
                    else None,
                }
            )
            next_seq += 1

    return {
        month: pl.DataFrame(
            rows,
            schema={
                "case_id": pl.Utf8,
                "customer_id": pl.Utf8,
                "related_transaction_id": pl.Utf8,
                "case_type": pl.Utf8,
                "channel": pl.Utf8,
                "opened_at": pl.Datetime,
                "closed_at": pl.Datetime,
                "status": pl.Utf8,
                "reopen_count": pl.Int64,
                "handling_employee_id": pl.Utf8,
                "satisfaction_score": pl.Int64,
            },
        )
        for month, rows in case_rows_by_month.items()
    }
