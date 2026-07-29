"""return — one row per returned sales line, transactional and append-only.

docs/domains/sales.md: "Returns are stored in fact_return_line, never as
negative rows in fact_sales_line" and "A return is attributed to the return
date, not the original sale date" — this entity mirrors that directly,
carrying `original_sales_line_id`/`original_transaction_id` foreign keys
back to stage 7's already-generated sales_line/sales_transaction, batched
by the *return's own* month rather than the original sale's month.

Unlike inventory_movement.py's self-contained RETURN_IN (a movement type
with no natural FK target), this entity samples actual sales_line rows,
since docs/domains/sales.md names `original_sales_line_key` as a real
foreign key a downstream consumer would join on. The two are not
reconciled row-for-row — both independently apply the same documented
per-channel return rates (1.4% store, 6.8% e-commerce), the same approach
already used for customer/employee and inventory_movement's RETURN_IN.

Return reason categories, disposition split (restocked vs written off),
and the return lag distribution have no documented figure behind them and
are implementation choices.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_RETURN_RATE_BY_CHANNEL = {
    "store": parameters.RETURN_RATE_STORE,
    "click_and_collect": parameters.RETURN_RATE_STORE,
    "ecommerce": parameters.RETURN_RATE_ECOMMERCE,
}
_RETURN_LAG_DAYS_RANGE = (2, 21)
_RESTOCKED_SHARE = 0.85
_RETURN_REASONS = (
    "Changed mind",
    "Wrong size or fit",
    "Defective or damaged",
    "Not as described",
    "Arrived late",
)
_RETURN_REASON_WEIGHTS = (0.35, 0.20, 0.20, 0.15, 0.10)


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


def generate(
    rng: np.random.Generator,
    sales_transaction_batches: dict[date, pl.DataFrame],
    sales_line_batches: dict[date, pl.DataFrame],
) -> dict[date, pl.DataFrame]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    return_rows_by_month: dict[date, list[dict]] = {m: [] for m in months}
    next_seq = 1

    for month in months:
        txn = sales_transaction_batches[month].select(
            ["transaction_id", "channel", "transaction_date", "customer_id"]
        )
        lines = sales_line_batches[month].select(
            ["line_id", "transaction_id", "product_id", "quantity", "net_amount"]
        )
        sales = lines.join(txn, on="transaction_id", how="left")

        rates = sales["channel"].replace_strict(
            _RETURN_RATE_BY_CHANNEL, default=parameters.RETURN_RATE_STORE
        )
        is_returned = rng.random(sales.height) < rates.to_numpy()
        returned = sales.filter(pl.Series(is_returned))
        if not returned.height:
            continue

        n = returned.height
        lag_days = rng.integers(*_RETURN_LAG_DAYS_RANGE, size=n)
        return_dates = [
            min(d + timedelta(days=int(lag)), parameters.HISTORY_END)
            for d, lag in zip(returned["transaction_date"].to_list(), lag_days, strict=True)
        ]
        reason_idx = rng.choice(len(_RETURN_REASONS), size=n, p=_RETURN_REASON_WEIGHTS)
        is_restocked = rng.random(n) < _RESTOCKED_SHARE

        rows = returned.with_columns(
            pl.Series("return_date", return_dates),
            pl.Series("return_reason", [_RETURN_REASONS[i] for i in reason_idx]),
            pl.Series("disposition", ["RESTOCKED" if r else "WRITTEN_OFF" for r in is_restocked]),
        ).rename(
            {
                "line_id": "original_sales_line_id",
                "transaction_id": "original_transaction_id",
                "quantity": "quantity_returned",
                "net_amount": "refund_amount",
            }
        )

        for row in rows.select(
            [
                "original_sales_line_id",
                "original_transaction_id",
                "product_id",
                "customer_id",
                "channel",
                "return_date",
                "quantity_returned",
                "refund_amount",
                "return_reason",
                "disposition",
            ]
        ).iter_rows(named=True):
            return_month = date(row["return_date"].year, row["return_date"].month, 1)
            row["return_id"] = f"RET{next_seq:010d}"
            next_seq += 1
            return_rows_by_month[return_month].append(row)

    return {
        month: pl.DataFrame(
            rows,
            schema={
                "return_id": pl.Utf8,
                "original_sales_line_id": pl.Utf8,
                "original_transaction_id": pl.Utf8,
                "product_id": pl.Utf8,
                "customer_id": pl.Utf8,
                "channel": pl.Utf8,
                "return_date": pl.Date,
                "quantity_returned": pl.Int64,
                "refund_amount": pl.Float64,
                "return_reason": pl.Utf8,
                "disposition": pl.Utf8,
            },
        )
        for month, rows in return_rows_by_month.items()
    }
