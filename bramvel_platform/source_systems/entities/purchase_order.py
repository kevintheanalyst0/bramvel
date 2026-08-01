"""Purchase order header, line, and goods receipt — transactional, append-only.

Unlike the master entities, these are extracted the way ERP/WMS actually
batch them: a header and its lines appear in the month the order was
*placed*; a receipt appears in the month it was *received*, which can be a
later month. docs/domains/procurement.md: `fact_purchase_order_line` is an
accumulating snapshot in the warehouse, built by EATP-001 joining these raw,
event-shaped extracts — the raw layer does not pre-accumulate anything.

Order volume comes straight from docs/business/parameters.md ("Purchase
orders issued: 1,240,000/year"), scaled by the profile factor. Lines per
order is *derived*, not invented: the "Expected row counts at dev" table
gives `fact_purchase_order_line` = 240,000/year at the dev profile, and
since both figures scale by the same factor, dividing them (240,000 /
(1,240,000 * dev_factor)) gives a scale-invariant ~193.5 lines per order —
consistent with a grocery retailer placing large, consolidated
replenishment orders per supplier per DC.

Unit cost is derived from the product's own selling price and the
documented gross margin (24.8%), not invented. OTIF outcome per line uses
each supplier's own `otif_rate`, already generated in supplier.py, so
delivery reliability is consistent with stage 2 rather than redrawn from
scratch.

Implementation choices with no documented figure behind them (lead time,
cancellation/partial-delivery rates, promised-date renegotiation magnitude,
warehouse split) are noted inline.

`_ORDER_QUANTITY_RANGE` **is** anchored to a documented figure, unlike the
others: found and fixed while investigating EATP-009's Inventory Turnover /
Stockout Rate acceptance criteria (see EATP-009's docs/model.md). The
original (10, 500), avg ~255 units/line, produced ~60M received units/year
against ~2M sold units/year at `dev` scale -- a ~29x purchases-vs-sales
mismatch present at *every* profile (both figures scale by the same
factor), so it wasn't a scaling bug -- it was simply the wrong absolute
magnitude for a retailer that buys roughly what it sells. Re-derived from
the platform's own generated output rather than invented: `fact_sales_line`
row/unit volume is already documented (`docs/business/parameters.md`,
"Expected row counts at dev": 959,041 lines/year) and this project's own
generated sales average ~2.16 units/line, giving ~2.07M units sold/year at
`dev`; dividing by this file's own 240,000 PO lines/year (dev) target gives
an anchored average of ~8.6 units/line, rounded to a (2, 16) range (mean
9.0) to keep some headroom for turnover growth and shrink/write-off
replacement rather than an exact 1:1 match.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_LINES_PER_PO_DEV_TARGET_PER_YEAR = (
    240_000  # docs/business/parameters.md, "Expected row counts at dev"
)
_DEV_FACTOR = parameters.SCALE_PROFILES["dev"].factor
_ORDERS_PER_YEAR_AT_DEV = parameters.PURCHASE_ORDERS_ISSUED_PER_YEAR * _DEV_FACTOR
AVG_LINES_PER_PO = _LINES_PER_PO_DEV_TARGET_PER_YEAR / _ORDERS_PER_YEAR_AT_DEV

_TOP_SUPPLIER_COUNT = 40  # docs/domains/procurement.md known issue
_TOP_SUPPLIER_SPEND_SHARE = 0.65  # illustrative: "a large share of spend"

_CANCELLED_LINE_RATE = 0.015
_LEAD_TIME_MEAN_DAYS = 10.0
_LEAD_TIME_STD_DAYS = 4.0
_LATE_EXTRA_DAYS_RANGE = (1, 21)
_SHORT_FRACTION_RANGE = (0.60, 0.97)
_IN_FULL_FRACTION_RANGE = (0.98, 1.05)
_PARTIAL_DELIVERY_RATE = 0.08
_PARTIAL_FIRST_SHARE_RANGE = (0.40, 0.70)
_PROMISED_DATE_RENEGOTIATION_RATE = 0.06  # docs/domains/procurement.md known issue
_RENEGOTIATION_GRACE_DAYS_RANGE = (2, 10)
_WAREHOUSE_DC_SHARE = 0.70
_ORDER_QUANTITY_RANGE = (2, 16)

_REPORTING_CURRENCY = parameters.REPORTING_CURRENCY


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


def _supplier_weights(supplier_ids: list[str], rng: np.random.Generator) -> np.ndarray:
    n = len(supplier_ids)
    top_n = min(_TOP_SUPPLIER_COUNT, n)
    top_positions = rng.choice(n, size=top_n, replace=False)
    weights = np.full(n, (1 - _TOP_SUPPLIER_SPEND_SHARE) / (n - top_n))
    weights[top_positions] = _TOP_SUPPLIER_SPEND_SHARE / top_n
    return weights / weights.sum()


def _supply_chain_employee_pool(
    department_df: pl.DataFrame, employee_month_df: pl.DataFrame
) -> list[str]:
    supply_chain_dept_ids = department_df.filter(
        (pl.col("department_group") == "corporate")
        & pl.col("department_name").str.starts_with("Supply Chain")
    )["department_id"].to_list()
    pool = employee_month_df.filter(pl.col("department_id").is_in(supply_chain_dept_ids))[
        "employee_id"
    ].to_list()
    return pool or employee_month_df["employee_id"].to_list()


def generate(
    rng: np.random.Generator,
    profile_factor: float,
    supplier_df: pl.DataFrame,
    warehouse_df: pl.DataFrame,
    department_df: pl.DataFrame,
    employee_snapshots: dict[date, pl.DataFrame],
    product_snapshots: dict[date, pl.DataFrame],
) -> tuple[dict[date, pl.DataFrame], dict[date, pl.DataFrame], dict[date, pl.DataFrame]]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    orders_per_month = max(
        1, round(parameters.PURCHASE_ORDERS_ISSUED_PER_YEAR * profile_factor / 12)
    )

    supplier_ids = supplier_df["supplier_id"].to_list()
    supplier_otif = dict(zip(supplier_df["supplier_id"], supplier_df["otif_rate"], strict=True))
    supplier_weights = _supplier_weights(supplier_ids, rng)

    warehouse_ids = warehouse_df["warehouse_id"].to_list()
    warehouse_types = dict(
        zip(warehouse_df["warehouse_id"], warehouse_df["warehouse_type"], strict=True)
    )
    dc_ids = [w for w in warehouse_ids if warehouse_types[w] == "distribution_centre"]
    rw_ids = [w for w in warehouse_ids if warehouse_types[w] == "regional_warehouse"]

    order_batches: dict[date, pl.DataFrame] = {}
    line_batches: dict[date, pl.DataFrame] = {}
    receipt_rows_by_month: dict[date, list[dict]] = {m: [] for m in months}

    next_po_seq = 1
    next_line_seq = 1
    next_receipt_seq = 1

    for month in months:
        month_end = _month_end(month)
        buyer_pool = _supply_chain_employee_pool(department_df, employee_snapshots[month])
        product_df = product_snapshots[month]
        product_ids = product_df["product_id"].to_list()
        product_prices = dict(
            zip(product_df["product_id"], product_df["base_price_eur"], strict=True)
        )

        n_orders = orders_per_month
        order_suppliers = rng.choice(supplier_ids, size=n_orders, p=supplier_weights)
        order_days = rng.integers(0, (month_end - month).days + 1, size=n_orders)
        order_dates = [month + timedelta(days=int(d)) for d in order_days]
        order_warehouses = []
        for _ in range(n_orders):
            pool = dc_ids if rng.random() < _WAREHOUSE_DC_SHARE else rw_ids
            order_warehouses.append(pool[rng.integers(0, len(pool))])
        order_buyers = [buyer_pool[rng.integers(0, len(buyer_pool))] for _ in range(n_orders)]
        lines_per_order = np.maximum(1, rng.poisson(AVG_LINES_PER_PO, size=n_orders))

        order_ids = [f"PO{next_po_seq + i:08d}" for i in range(n_orders)]
        next_po_seq += n_orders

        order_batches[month] = pl.DataFrame(
            {
                "po_id": order_ids,
                "order_date": order_dates,
                "supplier_id": order_suppliers.tolist(),
                "warehouse_id": order_warehouses,
                "buyer_employee_id": order_buyers,
                "currency_code": [_REPORTING_CURRENCY] * n_orders,
            }
        )

        line_rows = []
        for order_idx in range(n_orders):
            n_lines = int(lines_per_order[order_idx])
            n_lines = min(n_lines, len(product_ids))
            chosen = rng.choice(len(product_ids), size=n_lines, replace=False)
            po_id = order_ids[order_idx]
            order_date = order_dates[order_idx]
            supplier_id = order_suppliers[order_idx]
            warehouse_id = order_warehouses[order_idx]
            otif_rate = supplier_otif[supplier_id]
            renegotiated = rng.random() < _PROMISED_DATE_RENEGOTIATION_RATE

            lead_times = np.clip(
                rng.normal(_LEAD_TIME_MEAN_DAYS, _LEAD_TIME_STD_DAYS, size=n_lines), 1, 45
            )
            is_otif = rng.random(n_lines) < otif_rate
            is_cancelled = rng.random(n_lines) < _CANCELLED_LINE_RATE
            failure_roll = rng.random(n_lines)

            for j in range(n_lines):
                product_id = product_ids[chosen[j]]
                unit_cost = round(product_prices[product_id] * (1 - parameters.GROSS_MARGIN), 2)
                ordered_quantity = int(rng.integers(*_ORDER_QUANTITY_RANGE))
                promised_date = order_date + timedelta(days=round(lead_times[j]))
                line_id = f"POL{next_line_seq:09d}"
                next_line_seq += 1

                if is_cancelled[j]:
                    line_rows.append(
                        {
                            "po_line_id": line_id,
                            "po_id": po_id,
                            "line_number": j + 1,
                            "product_id": product_id,
                            "ordered_quantity": ordered_quantity,
                            "unit_cost_eur": unit_cost,
                            "promised_date": promised_date,
                            "status": "CANCELLED",
                        }
                    )
                    continue

                on_time = True
                in_full = True
                if not is_otif[j]:
                    if failure_roll[j] < 0.5:
                        on_time, in_full = False, True
                    elif failure_roll[j] < 0.8:
                        on_time, in_full = True, False
                    else:
                        on_time, in_full = False, False

                if on_time:
                    receipt_date = max(
                        promised_date - timedelta(days=int(rng.integers(0, 3))),
                        parameters.HISTORY_START,
                    )
                else:
                    receipt_date = promised_date + timedelta(
                        days=int(rng.integers(*_LATE_EXTRA_DAYS_RANGE))
                    )

                if renegotiated:
                    promised_date = max(promised_date, receipt_date) + timedelta(
                        days=int(rng.integers(*_RENEGOTIATION_GRACE_DAYS_RANGE))
                    )

                if receipt_date > parameters.HISTORY_END:
                    line_rows.append(
                        {
                            "po_line_id": line_id,
                            "po_id": po_id,
                            "line_number": j + 1,
                            "product_id": product_id,
                            "ordered_quantity": ordered_quantity,
                            "unit_cost_eur": unit_cost,
                            "promised_date": promised_date,
                            "status": "OPEN",
                        }
                    )
                    continue

                line_rows.append(
                    {
                        "po_line_id": line_id,
                        "po_id": po_id,
                        "line_number": j + 1,
                        "product_id": product_id,
                        "ordered_quantity": ordered_quantity,
                        "unit_cost_eur": unit_cost,
                        "promised_date": promised_date,
                        "status": "RECEIVED",
                    }
                )

                final_fraction = (
                    rng.uniform(*_IN_FULL_FRACTION_RANGE)
                    if in_full
                    else rng.uniform(*_SHORT_FRACTION_RANGE)
                )
                final_quantity = round(ordered_quantity * final_fraction, 2)
                receipt_month = date(receipt_date.year, receipt_date.month, 1)

                if rng.random() < _PARTIAL_DELIVERY_RATE:
                    first_share = rng.uniform(*_PARTIAL_FIRST_SHARE_RANGE)
                    first_quantity = round(final_quantity * first_share, 2)
                    first_date = max(
                        receipt_date - timedelta(days=int(rng.integers(3, 10))),
                        parameters.HISTORY_START,
                    )
                    first_month = date(first_date.year, first_date.month, 1)
                    receipt_rows_by_month[first_month].append(
                        {
                            "receipt_id": f"GRN{next_receipt_seq:09d}",
                            "po_line_id": line_id,
                            "warehouse_id": warehouse_id,
                            "receipt_date": first_date,
                            "received_quantity": first_quantity,
                        }
                    )
                    next_receipt_seq += 1
                    final_quantity = round(final_quantity - first_quantity, 2)

                receipt_rows_by_month[receipt_month].append(
                    {
                        "receipt_id": f"GRN{next_receipt_seq:09d}",
                        "po_line_id": line_id,
                        "warehouse_id": warehouse_id,
                        "receipt_date": receipt_date,
                        "received_quantity": final_quantity,
                    }
                )
                next_receipt_seq += 1

        line_batches[month] = pl.DataFrame(
            line_rows,
            schema={
                "po_line_id": pl.Utf8,
                "po_id": pl.Utf8,
                "line_number": pl.Int64,
                "product_id": pl.Utf8,
                "ordered_quantity": pl.Int64,
                "unit_cost_eur": pl.Float64,
                "promised_date": pl.Date,
                "status": pl.Utf8,
            },
        )

    receipt_batches = {
        month: pl.DataFrame(
            rows,
            schema={
                "receipt_id": pl.Utf8,
                "po_line_id": pl.Utf8,
                "warehouse_id": pl.Utf8,
                "receipt_date": pl.Date,
                "received_quantity": pl.Float64,
            },
        )
        for month, rows in receipt_rows_by_month.items()
    }

    return order_batches, line_batches, receipt_batches
