"""shipment — one row per shipment leg, transactional and append-only.

docs/domains/logistics.md: "A shipment is one leg. A DC to store to
customer journey is two shipment rows linked by parent_shipment_id."
Applied here as: click-and-collect orders (already generated in
sales_transaction) get one leg, DC/regional-warehouse -> collection store.
Pure e-commerce orders get two linked legs — DC -> regional warehouse,
then regional warehouse -> customer — rather than a single DC-to-doorstep
leg, since that is the two-leg journey the business rule actually
describes and the regional_warehouse dimension already exists for it.

"Failed delivery attempts create a new shipment row; the original keeps
status = 'FAILED'" is modelled directly: a failed leg's retry is a new
shipment row with `parent_shipment_id` pointing at the failed one.

Carriers (6, matching docs/domains/logistics.md's "two of six carriers
provide only dispatch and delivery events"), on-time rate, transit-time
ranges, and freight cost per kg have no documented figure behind them and
are implementation choices. Freight cost is allocated by weight, not value
or unit count, per the documented business rule.

is_complete/is_undamaged (EATP-015): docs/domains/logistics.md's Delivery
process step is "arrival is confirmed, discrepancies and damage recorded",
but no prior project captured either outcome. No business parameter covers
either rate, so — same treatment as on-time rate and failure rate above —
_COMPLETE_RATE/_UNDAMAGED_RATE are implementation choices, needed to make
Perfect Order Rate % computable at all. A FAILED leg never delivered, so
it is neither complete nor undamaged by construction, not by a coin flip.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_CARRIERS = (
    ("CAR1", "Iberia Express", True),
    ("CAR2", "TransEuropa Logistics", True),
    ("CAR3", "AndesCargo", True),
    ("CAR4", "QuickShip Partners", False),
    ("CAR5", "RegionalFleet", False),
    ("CAR6", "Bramvel Own Fleet", True),
)

_DC_TO_RW_TRANSIT_DAYS_RANGE = (1, 2)
_LAST_MILE_TRANSIT_DAYS_RANGE = (2, 5)
_CLICK_AND_COLLECT_TRANSIT_DAYS_RANGE = (1, 3)
_DISPATCH_LEAD_DAYS_RANGE = (0, 1)

_ON_TIME_RATE = 0.90
_LATE_EXTRA_DAYS_RANGE = (1, 4)
_FAILURE_RATE = 0.03
_COMPLETE_RATE = 0.97
_UNDAMAGED_RATE = 0.98

_WEIGHT_KG_PER_LINE_RANGE = (0.2, 3.0)
_FREIGHT_COST_PER_KG_RANGE = (0.8, 1.6)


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


def _clip_to_history(d: date) -> date:
    return min(max(d, parameters.HISTORY_START), parameters.HISTORY_END)


def generate(
    rng: np.random.Generator,
    warehouse_df: pl.DataFrame,
    sales_transaction_batches: dict[date, pl.DataFrame],
    sales_line_batches: dict[date, pl.DataFrame],
) -> dict[date, pl.DataFrame]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    dc_ids = warehouse_df.filter(warehouse_df["warehouse_type"] == "distribution_centre")[
        "warehouse_id"
    ].to_list()
    rw_ids = warehouse_df.filter(warehouse_df["warehouse_type"] == "regional_warehouse")[
        "warehouse_id"
    ].to_list()
    carrier_ids = [c[0] for c in _CARRIERS]

    shipment_batches: dict[date, pl.DataFrame] = {}
    next_seq = 1

    for month in months:
        txn = sales_transaction_batches[month]
        lines = sales_line_batches[month].select(["transaction_id", "quantity"])
        weight_by_txn = lines.group_by("transaction_id", maintain_order=True).agg(
            pl.col("quantity").sum().alias("_total_units")
        )
        txn = txn.join(weight_by_txn, on="transaction_id", how="left").with_columns(
            pl.col("_total_units").fill_null(1)
        )

        cc = txn.filter(pl.col("channel") == "click_and_collect")
        ecom = txn.filter(pl.col("channel") == "ecommerce")

        rows = []

        # --- click-and-collect: one leg, DC/RW -> collection store ---
        n_cc = cc.height
        if n_cc:
            origins = dc_ids + rw_ids
            origin_ids = [origins[i] for i in rng.integers(0, len(origins), size=n_cc)]
            order_dates = cc["transaction_date"].to_list()
            weights = [
                round(u * rng.uniform(*_WEIGHT_KG_PER_LINE_RANGE), 2)
                for u in cc["_total_units"].to_list()
            ]
            dispatch_lead = rng.integers(*_DISPATCH_LEAD_DAYS_RANGE, size=n_cc)
            dispatch = [order_dates[i] + timedelta(days=int(dispatch_lead[i])) for i in range(n_cc)]
            transit = rng.integers(*_CLICK_AND_COLLECT_TRANSIT_DAYS_RANGE, size=n_cc)
            promised = [
                _clip_to_history(dispatch[i] + timedelta(days=int(transit[i]))) for i in range(n_cc)
            ]
            is_late = rng.random(n_cc) < (1 - _ON_TIME_RATE)
            late_extra = rng.integers(*_LATE_EXTRA_DAYS_RANGE, size=n_cc)
            actual = [
                _clip_to_history(promised[i] + timedelta(days=int(late_extra[i])))
                if is_late[i]
                else promised[i]
                for i in range(n_cc)
            ]
            is_failed = rng.random(n_cc) < _FAILURE_RATE
            is_complete = rng.random(n_cc) < _COMPLETE_RATE
            is_undamaged = rng.random(n_cc) < _UNDAMAGED_RATE
            carriers = [carrier_ids[i] for i in rng.integers(0, len(carrier_ids), size=n_cc)]

            for i in range(n_cc):
                shipment_id = f"SHP{next_seq:010d}"
                next_seq += 1
                rows.append(
                    {
                        "shipment_id": shipment_id,
                        "parent_shipment_id": None,
                        "leg_number": 1,
                        "transaction_id": cc["transaction_id"][i],
                        "origin_type": "warehouse",
                        "origin_id": origin_ids[i],
                        "destination_type": "store",
                        "destination_id": cc["store_id"][i],
                        "carrier_id": carriers[i],
                        "dispatch_date": dispatch[i],
                        "promised_delivery_date": promised[i],
                        "actual_delivery_date": actual[i] if not is_failed[i] else None,
                        "status": "FAILED" if is_failed[i] else "DELIVERED",
                        "weight_kg": weights[i],
                        "is_complete": bool(is_complete[i]) and not is_failed[i],
                        "is_undamaged": bool(is_undamaged[i]) and not is_failed[i],
                    }
                )

        # --- pure e-commerce: two legs, DC -> RW -> customer ---
        n_ecom = ecom.height
        if n_ecom:
            order_dates = ecom["transaction_date"].to_list()
            weights = [
                round(u * rng.uniform(*_WEIGHT_KG_PER_LINE_RANGE), 2)
                for u in ecom["_total_units"].to_list()
            ]
            origin_dc = [dc_ids[i] for i in rng.integers(0, len(dc_ids), size=n_ecom)]
            dest_rw = [rw_ids[i] for i in rng.integers(0, len(rw_ids), size=n_ecom)]
            transaction_ids = ecom["transaction_id"].to_list()

            leg1_dispatch_lead = rng.integers(*_DISPATCH_LEAD_DAYS_RANGE, size=n_ecom)
            leg1_dispatch = [
                order_dates[i] + timedelta(days=int(leg1_dispatch_lead[i])) for i in range(n_ecom)
            ]
            leg1_transit = rng.integers(*_DC_TO_RW_TRANSIT_DAYS_RANGE, size=n_ecom)
            leg1_delivered = [
                _clip_to_history(leg1_dispatch[i] + timedelta(days=int(leg1_transit[i])))
                for i in range(n_ecom)
            ]

            leg2_transit = rng.integers(*_LAST_MILE_TRANSIT_DAYS_RANGE, size=n_ecom)
            leg2_promised = [
                _clip_to_history(leg1_delivered[i] + timedelta(days=int(leg2_transit[i])))
                for i in range(n_ecom)
            ]
            is_late = rng.random(n_ecom) < (1 - _ON_TIME_RATE)
            late_extra = rng.integers(*_LATE_EXTRA_DAYS_RANGE, size=n_ecom)
            leg2_actual = [
                _clip_to_history(leg2_promised[i] + timedelta(days=int(late_extra[i])))
                if is_late[i]
                else leg2_promised[i]
                for i in range(n_ecom)
            ]
            is_failed = rng.random(n_ecom) < _FAILURE_RATE
            leg1_is_complete = rng.random(n_ecom) < _COMPLETE_RATE
            leg1_is_undamaged = rng.random(n_ecom) < _UNDAMAGED_RATE
            leg2_is_complete = rng.random(n_ecom) < _COMPLETE_RATE
            leg2_is_undamaged = rng.random(n_ecom) < _UNDAMAGED_RATE
            carriers = [carrier_ids[i] for i in rng.integers(0, len(carrier_ids), size=n_ecom)]

            for i in range(n_ecom):
                leg1_id = f"SHP{next_seq:010d}"
                next_seq += 1
                rows.append(
                    {
                        "shipment_id": leg1_id,
                        "parent_shipment_id": None,
                        "leg_number": 1,
                        "transaction_id": transaction_ids[i],
                        "origin_type": "warehouse",
                        "origin_id": origin_dc[i],
                        "destination_type": "warehouse",
                        "destination_id": dest_rw[i],
                        "carrier_id": "CAR6",
                        "dispatch_date": leg1_dispatch[i],
                        "promised_delivery_date": leg1_delivered[i],
                        "actual_delivery_date": leg1_delivered[i],
                        "status": "DELIVERED",
                        "weight_kg": weights[i],
                        "is_complete": bool(leg1_is_complete[i]),
                        "is_undamaged": bool(leg1_is_undamaged[i]),
                    }
                )
                leg2_id = f"SHP{next_seq:010d}"
                next_seq += 1
                rows.append(
                    {
                        "shipment_id": leg2_id,
                        "parent_shipment_id": leg1_id,
                        "leg_number": 2,
                        "transaction_id": transaction_ids[i],
                        "origin_type": "warehouse",
                        "origin_id": dest_rw[i],
                        "destination_type": "customer",
                        "destination_id": transaction_ids[i],
                        "carrier_id": carriers[i],
                        "dispatch_date": leg1_delivered[i],
                        "promised_delivery_date": leg2_promised[i],
                        "actual_delivery_date": leg2_actual[i] if not is_failed[i] else None,
                        "status": "FAILED" if is_failed[i] else "DELIVERED",
                        "weight_kg": weights[i],
                        "is_complete": bool(leg2_is_complete[i]) and not is_failed[i],
                        "is_undamaged": bool(leg2_is_undamaged[i]) and not is_failed[i],
                    }
                )

        month_df = pl.DataFrame(
            rows,
            schema={
                "shipment_id": pl.Utf8,
                "parent_shipment_id": pl.Utf8,
                "leg_number": pl.Int64,
                "transaction_id": pl.Utf8,
                "origin_type": pl.Utf8,
                "origin_id": pl.Utf8,
                "destination_type": pl.Utf8,
                "destination_id": pl.Utf8,
                "carrier_id": pl.Utf8,
                "dispatch_date": pl.Date,
                "promised_delivery_date": pl.Date,
                "actual_delivery_date": pl.Date,
                "status": pl.Utf8,
                "weight_kg": pl.Float64,
                "is_complete": pl.Boolean,
                "is_undamaged": pl.Boolean,
            },
        )
        rate_per_kg = rng.uniform(*_FREIGHT_COST_PER_KG_RANGE, size=max(month_df.height, 1))[
            : month_df.height
        ]
        month_df = month_df.with_columns(
            (pl.col("weight_kg") * pl.Series(rate_per_kg)).round(2).alias("freight_cost_eur")
        )
        shipment_batches[month] = month_df

    return shipment_batches
