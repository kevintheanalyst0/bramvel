"""inventory_movement (append-only events) and inventory_snapshot (weekly).

docs/domains/inventory.md fixes the movement types: RECEIPT, SALE,
TRANSFER_IN, TRANSFER_OUT, ADJUSTMENT, SHRINK, RETURN_IN, WRITE_OFF.

RECEIPT and SALE are not independently simulated — they are reshaped
directly from goods_receipt/purchase_order_line and sales_line/
sales_transaction (already generated), aggregated to (product, location,
day) rather than kept at the individual receipt/sale-line grain. That
aggregation is a deliberate, practically-forced choice: the documented
"Expected row counts at dev" target for fact_inventory_movement
(1,100,000/year) is roughly five times smaller than the combined
goods_receipt + sales_line volume at that same profile, so a 1:1 reshape
cannot match it — grouping by day is the natural way a real inventory
system nets out same-day activity for a SKU-location, and it lands in the
right order of magnitude.

TRANSFER_IN/OUT model weekly DC->store replenishment sized to that week's
store-level sales (an implementation choice — no documented replenishment
rule exists to reproduce exactly). ADJUSTMENT/SHRINK follow the documented
per-format cycle-count cadence (hyper monthly, express quarterly; market
interpolated to bimonthly), weighted higher for Health & Beauty per the
realism table.

**The cycle-count sample rate is calibrated against the documented
1.6%-of-revenue shrinkage figure** (`SHRINKAGE_SHARE_OF_REVENUE`) — this
docstring used to claim SHRINK already followed that figure, but no code
ever referenced the parameter: the original 1-in-20 (5%) sample of each
store's active assortment, at 1-5 units per sampled SKU, was never derived
from anything and measured at ~1.8x the documented rate (dev scale: 2.90%
of revenue vs. the documented 1.6%). `_CYCLE_COUNT_SAMPLE_DIVISOR` is
re-derived the same way `purchase_order.py`'s `_ORDER_QUANTITY_RANGE` was —
from the platform's own measured output, not invented: 20 x (2.90% / 1.6%)
≈ 36.
RETURN_IN uses the documented per-channel return rates directly against
that period's SALE volume — self-contained here, since stage 9 (return)
generates the customer-facing return record independently using the same
rates rather than needing to reference the identical row (same approach
already used for customer/employee).

inventory_snapshot is scoped to (product, location) pairs with at least
one movement in that specific week, not the full assortment every week.
Snapshotting the full ~13M-row opening position (docs: inventory_position)
every one of 260 weeks would be ~3.4 billion rows — implementable in
principle under "dimensions keep full cardinality" (confirmed with Kevin
for the one-time opening position in stage 6) but not for a *recurring*
fact, and not what a single-machine generator (docs/governance/stack.md)
can produce. Scoping to weekly activity keeps volume tied to activity
(which does scale with the profile factor) and matches the order of
magnitude of the documented dev-profile target, at the cost of not
re-stating the balance of slow-moving stock that had no activity that
week.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_FRESH_FOOD_CATEGORY = "Fresh Food"
_HEALTH_BEAUTY_CATEGORY = "Health & Beauty"

_RETURN_RATE_BY_CHANNEL = {
    "store": parameters.RETURN_RATE_STORE,
    "click_and_collect": parameters.RETURN_RATE_STORE,
    "ecommerce": parameters.RETURN_RATE_ECOMMERCE,
}
_RETURN_LAG_DAYS_RANGE = (2, 14)

_CYCLE_COUNT_MONTHS_BY_FORMAT = {"hyper": 1, "market": 2, "express": 3}
# 20 x (2.90% measured / 1.6% documented SHRINKAGE_SHARE_OF_REVENUE) ~= 36 --
# see module docstring. Was a flat 20 (5% of a store's active assortment
# sampled per cycle count), never actually tied to the documented figure.
_CYCLE_COUNT_SAMPLE_DIVISOR = 36
_SHRINK_HEALTH_BEAUTY_MULTIPLIER = 2.0
_WRITE_OFF_RATE_OF_ADJUSTED_LINES = 0.15

_STORE_SOURCE_DC_SHARE = 0.70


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


def _sundays_in_month(month: date) -> list[date]:
    month_end = _month_end(month)
    return [
        month + timedelta(days=i)
        for i in range((month_end - month).days + 1)
        if (month + timedelta(days=i)).weekday() == 6
    ]


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def generate(
    rng: np.random.Generator,
    store_df: pl.DataFrame,
    warehouse_df: pl.DataFrame,
    inventory_position_df: pl.DataFrame,
    purchase_order_line_batches: dict[date, pl.DataFrame],
    goods_receipt_batches: dict[date, pl.DataFrame],
    sales_transaction_batches: dict[date, pl.DataFrame],
    sales_line_batches: dict[date, pl.DataFrame],
    product_snapshots: dict[date, pl.DataFrame],
) -> tuple[dict[date, pl.DataFrame], dict[date, pl.DataFrame]]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)

    po_line_lookup = pl.concat(
        [df.select(["po_line_id", "product_id"]) for df in purchase_order_line_batches.values()]
    )

    store_ids = store_df["store_id"].to_list()
    dc_ids = warehouse_df.filter(warehouse_df["warehouse_type"] == "distribution_centre")[
        "warehouse_id"
    ].to_list()
    rw_ids = warehouse_df.filter(warehouse_df["warehouse_type"] == "regional_warehouse")[
        "warehouse_id"
    ].to_list()
    all_warehouse_ids = dc_ids + rw_ids
    store_format_by_id = dict(zip(store_df["store_id"], store_df["store_format"], strict=True))

    # A store's replenishment source is fixed once, not re-picked every week.
    source_warehouse_by_store = {}
    for s in store_ids:
        pool = dc_ids if rng.random() < _STORE_SOURCE_DC_SHARE else rw_ids
        source_warehouse_by_store[s] = pool[rng.integers(0, len(pool))]

    ecommerce_fulfilment_dc = {}  # filled lazily per month for pure e-commerce lines

    balance: dict[tuple[str, str], float] = dict(
        zip(
            zip(
                inventory_position_df["product_id"].to_list(),
                inventory_position_df["location_id"].to_list(),
                strict=True,
            ),
            inventory_position_df["on_hand_quantity"].to_list(),
            strict=True,
        )
    )

    movement_batches: dict[date, pl.DataFrame] = {}
    snapshot_batches: dict[date, pl.DataFrame] = {}
    next_movement_seq = 1
    next_snapshot_seq = 1

    for month in months:
        category_by_product = dict(
            zip(
                product_snapshots[month]["product_id"],
                product_snapshots[month]["category"],
                strict=True,
            )
        )

        # --- RECEIPT ---
        receipts = goods_receipt_batches[month].join(po_line_lookup, on="po_line_id", how="left")
        receipt_moves = (
            receipts.group_by(["product_id", "warehouse_id", "receipt_date"], maintain_order=True)
            .agg(pl.col("received_quantity").sum().alias("quantity"))
            .rename({"warehouse_id": "location_id", "receipt_date": "movement_date"})
            .with_columns(pl.lit("RECEIPT").alias("movement_type"))
        )

        # --- SALE ---
        txn = sales_transaction_batches[month].select(
            ["transaction_id", "channel", "store_id", "transaction_date"]
        )
        lines = sales_line_batches[month].select(["transaction_id", "product_id", "quantity"])
        sales = lines.join(txn, on="transaction_id", how="left")

        if month not in ecommerce_fulfilment_dc:
            ecommerce_fulfilment_dc[month] = dc_ids[rng.integers(0, len(dc_ids))]
        sales = sales.with_columns(
            pl.when(pl.col("channel") == "ecommerce")
            .then(pl.lit(ecommerce_fulfilment_dc[month]))
            .otherwise(pl.col("store_id"))
            .alias("location_id")
        )

        sale_moves = (
            sales.group_by(["product_id", "location_id", "transaction_date"], maintain_order=True)
            .agg(pl.col("quantity").sum().alias("_gross_quantity"))
            .rename({"transaction_date": "movement_date"})
            .with_columns(
                (-pl.col("_gross_quantity")).alias("quantity"),
                pl.lit("SALE").alias("movement_type"),
            )
            .drop("_gross_quantity")
        )

        # --- RETURN_IN --- (sampled from that month's SALE aggregates)
        return_rows = []
        sale_rows = sale_moves.join(
            sales.select(["product_id", "location_id", "channel"]).unique(
                subset=["product_id", "location_id"]
            ),
            on=["product_id", "location_id"],
            how="left",
        )
        for row in sale_rows.iter_rows(named=True):
            rate = _RETURN_RATE_BY_CHANNEL.get(row["channel"], parameters.RETURN_RATE_STORE)
            if rng.random() < rate:
                qty = max(1, round(-row["quantity"] * rate))
                return_date = row["movement_date"] + timedelta(
                    days=int(rng.integers(*_RETURN_LAG_DAYS_RANGE))
                )
                return_rows.append(
                    {
                        "product_id": row["product_id"],
                        "location_id": row["location_id"],
                        "movement_date": min(return_date, parameters.HISTORY_END),
                        "quantity": qty,
                        "movement_type": "RETURN_IN",
                    }
                )
        return_moves = pl.DataFrame(
            return_rows,
            schema={
                "product_id": pl.Utf8,
                "location_id": pl.Utf8,
                "movement_date": pl.Date,
                "quantity": pl.Int64,
                "movement_type": pl.Utf8,
            },
        )

        # --- TRANSFER_IN / TRANSFER_OUT --- (weekly, sized to that week's store sales)
        sales_with_week = sale_rows.filter(pl.col("channel") != "ecommerce").with_columns(
            pl.col("movement_date")
            .map_elements(lambda d: _week_start(d), return_dtype=pl.Date)
            .alias("_week_start")
        )
        weekly_store_demand = sales_with_week.group_by(
            ["product_id", "location_id", "_week_start"], maintain_order=True
        ).agg((-pl.col("quantity")).sum().alias("_demand"))
        transfer_in_rows = weekly_store_demand.rename(
            {"_week_start": "movement_date", "_demand": "quantity"}
        ).with_columns(pl.lit("TRANSFER_IN").alias("movement_type"))
        transfer_out_rows = transfer_in_rows.with_columns(
            pl.col("location_id")
            .replace_strict(source_warehouse_by_store, default=all_warehouse_ids[0])
            .alias("location_id"),
            (-pl.col("quantity")).alias("quantity"),
            pl.lit("TRANSFER_OUT").alias("movement_type"),
        )

        # --- ADJUSTMENT / SHRINK / WRITE_OFF --- (per store, on its cycle-count cadence)
        cycle_rows = []
        for store_id, store_format in store_format_by_id.items():
            cadence = _CYCLE_COUNT_MONTHS_BY_FORMAT[store_format]
            month_index = (month.year - parameters.HISTORY_START.year) * 12 + (month.month - 1)
            if month_index % cadence != 0:
                continue
            store_products = (
                sale_rows.filter(pl.col("location_id") == store_id)["product_id"]
                .unique(maintain_order=True)
                .to_list()
            )
            if not store_products:
                continue
            sample_size = min(
                len(store_products), max(1, len(store_products) // _CYCLE_COUNT_SAMPLE_DIVISOR)
            )
            sampled = rng.choice(store_products, size=sample_size, replace=False)
            for product_id in sampled:
                is_health_beauty = category_by_product.get(product_id) == _HEALTH_BEAUTY_CATEGORY
                multiplier = _SHRINK_HEALTH_BEAUTY_MULTIPLIER if is_health_beauty else 1.0
                shrink_qty = max(1, round(rng.uniform(1, 5) * multiplier))
                count_day = min(_month_end(month), parameters.HISTORY_END)
                cycle_rows.append(
                    {
                        "product_id": product_id,
                        "location_id": store_id,
                        "movement_date": count_day,
                        "quantity": -shrink_qty,
                        "movement_type": "SHRINK",
                    }
                )
                if rng.random() < _WRITE_OFF_RATE_OF_ADJUSTED_LINES:
                    cycle_rows.append(
                        {
                            "product_id": product_id,
                            "location_id": store_id,
                            "movement_date": count_day,
                            "quantity": -max(1, round(rng.uniform(1, 3))),
                            "movement_type": "WRITE_OFF",
                        }
                    )
                else:
                    adjustment_qty = int(rng.integers(-2, 3))
                    if adjustment_qty:
                        cycle_rows.append(
                            {
                                "product_id": product_id,
                                "location_id": store_id,
                                "movement_date": count_day,
                                "quantity": adjustment_qty,
                                "movement_type": "ADJUSTMENT",
                            }
                        )
        cycle_moves = pl.DataFrame(
            cycle_rows,
            schema={
                "product_id": pl.Utf8,
                "location_id": pl.Utf8,
                "movement_date": pl.Date,
                "quantity": pl.Int64,
                "movement_type": pl.Utf8,
            },
        )

        _cols = ["product_id", "location_id", "movement_date", "quantity", "movement_type"]
        all_moves = pl.concat(
            [
                receipt_moves.select(_cols).with_columns(pl.col("quantity").cast(pl.Float64)),
                sale_moves.select(_cols).with_columns(pl.col("quantity").cast(pl.Float64)),
                return_moves.select(_cols).with_columns(pl.col("quantity").cast(pl.Float64)),
                transfer_in_rows.select(_cols).with_columns(pl.col("quantity").cast(pl.Float64)),
                transfer_out_rows.select(_cols).with_columns(pl.col("quantity").cast(pl.Float64)),
                cycle_moves.select(_cols).with_columns(pl.col("quantity").cast(pl.Float64)),
            ]
        )
        all_moves = all_moves.with_row_index("movement_id").with_columns(
            (pl.col("movement_id") + next_movement_seq)
            .cast(pl.Utf8)
            .str.pad_start(10, "0")
            .alias("movement_id"),
            pl.lit("MOV").alias("_prefix"),
        )
        all_moves = all_moves.with_columns(
            (pl.col("_prefix") + pl.col("movement_id")).alias("movement_id")
        ).drop("_prefix")
        next_movement_seq += all_moves.height
        movement_batches[month] = all_moves.select(
            [
                "movement_id",
                "movement_date",
                "movement_type",
                "product_id",
                "location_id",
                "quantity",
            ]
        )

        # --- weekly snapshot, scoped to (product, location) pairs active that week ---
        snapshot_rows = []
        for sunday in _sundays_in_month(month):
            week_start = _week_start(sunday)
            week_moves = movement_batches[month].filter(
                (pl.col("movement_date") >= week_start) & (pl.col("movement_date") <= sunday)
            )
            week_net = week_moves.group_by(["product_id", "location_id"], maintain_order=True).agg(
                pl.col("quantity").sum().alias("_net")
            )
            for row in week_net.iter_rows(named=True):
                key = (row["product_id"], row["location_id"])
                new_balance = max(0, balance.get(key, 0) + row["_net"])
                balance[key] = new_balance
                snapshot_rows.append(
                    {
                        "product_id": row["product_id"],
                        "location_id": row["location_id"],
                        "snapshot_date": sunday,
                        "on_hand_quantity": new_balance,
                    }
                )

        snapshot_df = pl.DataFrame(
            snapshot_rows,
            schema={
                "product_id": pl.Utf8,
                "location_id": pl.Utf8,
                "snapshot_date": pl.Date,
                "on_hand_quantity": pl.Float64,
            },
        )
        snapshot_df = snapshot_df.with_row_index("snapshot_id").with_columns(
            (pl.col("snapshot_id") + next_snapshot_seq)
            .cast(pl.Utf8)
            .str.pad_start(10, "0")
            .alias("_seq")
        )
        snapshot_df = snapshot_df.with_columns(
            (pl.lit("SNP") + pl.col("_seq")).alias("snapshot_id")
        ).drop("_seq")
        next_snapshot_seq += snapshot_df.height
        snapshot_batches[month] = snapshot_df.select(
            ["snapshot_id", "snapshot_date", "product_id", "location_id", "on_hand_quantity"]
        )

    return movement_batches, snapshot_batches
