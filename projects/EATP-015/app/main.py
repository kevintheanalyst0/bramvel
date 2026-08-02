"""EATP-015's Operational Performance Analytics dashboard -- FastAPI + Apache
ECharts.

Same architecture as EATP-008/009/010 (docs/adr/ADR-008, ADR-015): every KPI
the semantic layer already exposes calls
bramvel_platform.semantic.engine.resolver.resolve() directly, never a
reimplemented formula. Three views need something the resolver's single
grouped-aggregate query cannot produce cleanly -- the warehouse x month
service-level heatmap, the store-level failure-vs-sales scatter and the
carrier transit-time breakdown -- so those read `mart_operations` / `core`
directly, per docs/architecture/platform.md ("Consumers read core and
mart_* only") and the precedent EATP-009/010 set.

on_time_delivery_pct_logistics and perfect_order_rate_pct were `blocked` in
bramvel_platform/semantic/registry/logistics.yaml until this project fixed a
dropped-column bug in fact_shipment and added two new synthetic columns
(is_complete, is_undamaged) -- see that file and fact_shipment.sql's header
for the full account, and this project's docs/model.md.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-015
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

# docs/business/parameters.md: history is 2021-01-01..2025-12-31.
HISTORY_START = "2021-01-01"
HISTORY_END = "2025-12-31"
CURRENT_FY_START = "2025-01-01"
CURRENT_FY_END = "2025-12-31"

# shipment.py's _CARRIERS tuple: the third element (unused by the generator
# itself) marks which carriers report full transit tracking vs. only
# dispatch/delivery events -- docs/domains/logistics.md: "Two of six carriers
# provide only dispatch and delivery events, so transit-time analysis is
# partial." Reproduced here as a small reference lookup, the same treatment
# EATP-014 gave its own non-catalogued display groupings -- not a new
# dim_carrier: conformed-dimensions.md keeps carrier_id a degenerate
# attribute (no dim_carrier in the catalog's 12).
_CARRIERS = {
    "CAR1": ("Iberia Express", True),
    "CAR2": ("TransEuropa Logistics", True),
    "CAR3": ("AndesCargo", True),
    "CAR4": ("QuickShip Partners", False),
    "CAR5": ("RegionalFleet", False),
    "CAR6": ("Bramvel Own Fleet", True),
}

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    _state["registry"] = load_registry()
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Operational Performance Analytics",
    description="EATP-015 -- calls the semantic layer directly (ADR-008 / ADR-015).",
    lifespan=lifespan,
)


def _resolve(
    metric: str,
    dimensions: list[str] | None = None,
    filters: dict | None = None,
    period_start: str | None = None,
    period_end: str | None = None,
) -> list[dict]:
    request = QueryRequest(
        metric=metric,
        dimensions=dimensions or [],
        filters=filters or {},
        period_start=period_start,
        period_end=period_end,
    )
    # A fresh cursor per call, not the shared connection directly -- FastAPI
    # runs each sync endpoint in its own threadpool thread and a page fires
    # several requests concurrently; see EATP-008's docs/model.md for the
    # concurrency bug this pattern avoids.
    return resolve(_state["con"].cursor(), request, _state["registry"])


def _scalar(metric: str, **kwargs) -> float | None:
    rows = _resolve(metric, **kwargs)
    return rows[0][metric] if rows else None


def _mart(sql: str) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql)
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


_MONTH_LABELS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]  # fmt: skip


def _month_label(year: int, month: int) -> str:
    return f"{_MONTH_LABELS[month - 1]} {str(year)[2:]}"


@app.get("/api/network-performance")
def network_performance() -> dict:
    kpis = {
        "shipments": _scalar("shipments", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "on_time_delivery_pct": _scalar(
            "on_time_delivery_pct_logistics",
            period_start=CURRENT_FY_START,
            period_end=CURRENT_FY_END,
        ),
        "perfect_order_rate_pct": _scalar(
            "perfect_order_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "cost_per_shipment": _scalar(
            "cost_per_shipment", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    monthly_rows = _mart("""
        SELECT
            year, month,
            SUM(shipment_count) AS shipment_count,
            SUM(on_time_count) AS on_time_count,
            SUM(perfect_order_count) AS perfect_order_count
        FROM mart_operations.operations_shipment_performance_by_warehouse_month
        WHERE destination_type <> 'warehouse'
        GROUP BY year, month
        ORDER BY year, month
    """)
    monthly_trend = [
        {
            "label": _month_label(r["year"], r["month"]),
            "on_time_pct": r["on_time_count"] / r["shipment_count"]
            if r["shipment_count"]
            else None,
            "perfect_order_pct": r["perfect_order_count"] / r["shipment_count"]
            if r["shipment_count"]
            else None,
        }
        for r in monthly_rows
    ]

    by_warehouse_rows = _mart("""
        SELECT
            w.warehouse_id, w.warehouse_type,
            SUM(m.shipment_count) AS shipment_count,
            SUM(m.on_time_count) AS on_time_count,
            SUM(m.perfect_order_count) AS perfect_order_count
        FROM mart_operations.operations_shipment_performance_by_warehouse_month AS m
        INNER JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        WHERE m.destination_type <> 'warehouse'
            AND m.year = 2025
            AND w.is_current
        GROUP BY w.warehouse_id, w.warehouse_type
        HAVING SUM(m.shipment_count) > 0
        ORDER BY SUM(m.perfect_order_count) / SUM(m.shipment_count) DESC
    """)
    by_warehouse = [
        {
            "warehouse_id": r["warehouse_id"],
            "warehouse_type": r["warehouse_type"],
            "on_time_pct": r["on_time_count"] / r["shipment_count"],
            "perfect_order_pct": r["perfect_order_count"] / r["shipment_count"],
        }
        for r in by_warehouse_rows
    ]

    # Leg duration (dispatch -> delivery), DELIVERED legs only -- valid for
    # every carrier, since all six report at least dispatch and delivery
    # events. What is NOT possible for CAR4/CAR5 is a finer, multi-stage
    # transit breakdown -- docs/domains/logistics.md's "two of six carriers
    # provide only dispatch and delivery events, so transit-time analysis is
    # partial" -- surfaced as a caveat alongside this chart, not a reason to
    # omit it.
    transit_rows = _mart("""
        SELECT
            f.carrier_id,
            AVG(DATE_DIFF('day', dd.calendar_date, ddel.calendar_date)) AS avg_transit_days,
            COUNT(*) AS leg_count
        FROM core.fact_shipment AS f
        INNER JOIN core.dim_date AS dd ON f.dispatch_date_key = dd.date_key
        INNER JOIN core.dim_date AS ddel ON f.delivery_date_key = ddel.date_key
        WHERE f.status = 'DELIVERED'
        GROUP BY f.carrier_id
        ORDER BY avg_transit_days
    """)
    transit_by_carrier = [
        {
            "carrier_id": r["carrier_id"],
            "carrier_name": _CARRIERS.get(r["carrier_id"], (r["carrier_id"], True))[0],
            "avg_transit_days": r["avg_transit_days"],
            "leg_count": r["leg_count"],
            "full_tracking": _CARRIERS.get(r["carrier_id"], (r["carrier_id"], True))[1],
        }
        for r in transit_rows
    ]

    return {
        "profile": "dev (scale factor 0.001)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "monthly_trend": monthly_trend,
        "by_warehouse": by_warehouse,
        "transit_by_carrier": transit_by_carrier,
        "partial_tracking_carriers": [name for name, full in _CARRIERS.values() if not full],
    }


@app.get("/api/service-levels")
def service_levels() -> dict:
    store_rows = _mart("""
        SELECT
            SUM(shipment_count) AS shipment_count,
            SUM(on_time_count) AS on_time_count,
            SUM(perfect_order_count) AS perfect_order_count
        FROM mart_operations.operations_shipment_performance_by_warehouse_month
        WHERE destination_type = 'store'
    """)[0]
    kpis = {
        "dc_to_store_shipments": store_rows["shipment_count"],
        "dc_to_store_on_time_pct": (
            store_rows["on_time_count"] / store_rows["shipment_count"]
            if store_rows["shipment_count"]
            else None
        ),
        "dc_to_store_perfect_order_pct": (
            store_rows["perfect_order_count"] / store_rows["shipment_count"]
            if store_rows["shipment_count"]
            else None
        ),
    }

    heatmap_rows = _mart("""
        SELECT w.warehouse_id, m.year, m.month, m.on_time_count, m.shipment_count
        FROM mart_operations.operations_shipment_performance_by_warehouse_month AS m
        INNER JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        WHERE m.destination_type = 'store' AND w.is_current
        ORDER BY w.warehouse_id, m.year, m.month
    """)
    warehouses = sorted({r["warehouse_id"] for r in heatmap_rows})
    months = sorted({(r["year"], r["month"]) for r in heatmap_rows})
    month_labels = [_month_label(y, m) for y, m in months]
    month_index = {ym: i for i, ym in enumerate(months)}
    warehouse_index = {w: i for i, w in enumerate(warehouses)}
    heatmap = [
        [
            month_index[(r["year"], r["month"])],
            warehouse_index[r["warehouse_id"]],
            round(r["on_time_count"] / r["shipment_count"] * 100, 1) if r["shipment_count"] else 0,
        ]
        for r in heatmap_rows
        if r["shipment_count"]
    ]

    throughput_rows = _mart("""
        SELECT
            w.warehouse_id, w.warehouse_type,
            SUM(m.shipment_count) AS shipment_count,
            SUM(m.weight_kg) AS weight_kg
        FROM mart_operations.operations_shipment_performance_by_warehouse_month AS m
        INNER JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        WHERE m.year = 2025 AND w.is_current
        GROUP BY w.warehouse_id, w.warehouse_type
        ORDER BY weight_kg DESC
    """)

    return {
        "kpis": kpis,
        "heatmap": {"warehouses": warehouses, "months": month_labels, "cells": heatmap},
        "throughput_by_warehouse": throughput_rows,
    }


@app.get("/api/customer-service")
def customer_service() -> dict:
    kpis = {
        "cases": _scalar("cases", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "first_contact_resolution_pct": _scalar(
            "first_contact_resolution_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "average_resolution_time": _scalar(
            "average_resolution_time", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "cases_per_1000_transactions": _scalar(
            "cases_per_1000_transactions", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    by_type_rows = _mart("""
        SELECT year, month, case_type, SUM(case_count) AS case_count
        FROM mart_operations.operations_service_case_by_type_channel_month
        GROUP BY year, month, case_type
        ORDER BY year, month
    """)
    months = sorted({(r["year"], r["month"]) for r in by_type_rows})
    month_labels = [_month_label(y, m) for y, m in months]
    case_types = sorted({r["case_type"] for r in by_type_rows})
    by_month_type: dict[tuple[int, int, str], int] = {
        (r["year"], r["month"], r["case_type"]): r["case_count"] for r in by_type_rows
    }
    volume_by_type = [
        {
            "name": ct,
            "data": [by_month_type.get((y, m, ct), 0) for y, m in months],
        }
        for ct in case_types
    ]

    channel_rows = _mart("""
        SELECT c.channel_name, SUM(m.case_count) AS case_count
        FROM mart_operations.operations_service_case_by_type_channel_month AS m
        INNER JOIN core.dim_sales_channel AS c ON m.sales_channel_key = c.sales_channel_key
        WHERE m.year = 2025
        GROUP BY c.channel_name
        HAVING SUM(m.case_count) > 0
        ORDER BY case_count DESC
    """)

    return {
        "kpis": kpis,
        "month_labels": month_labels,
        "volume_by_type": volume_by_type,
        "channel_mix": channel_rows,
        "in_store_understated_note": (
            "In-store complaints are frequently resolved without a case being "
            "logged, so store service volume is understated (docs/domains/"
            "customer-service.md)."
        ),
    }


@app.get("/api/incident-impact")
def incident_impact() -> dict:
    kpis = {
        "perfect_order_rate_pct": _scalar(
            "perfect_order_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "cases": _scalar("cases", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
    }
    failed_rows = _mart("""
        SELECT SUM(failed_count) AS failed_count
        FROM mart_operations.operations_shipment_performance_by_warehouse_month
        WHERE destination_type <> 'warehouse' AND year = 2025
    """)[0]
    kpis["failed_shipments"] = failed_rows["failed_count"]

    reopened_rows = _mart("""
        SELECT SUM(case_count) AS case_count, SUM(reopened_count) AS reopened_count
        FROM mart_operations.operations_service_case_by_type_channel_month
        WHERE year = 2025
    """)[0]
    kpis["reopened_case_pct"] = (
        reopened_rows["reopened_count"] / reopened_rows["case_count"]
        if reopened_rows["case_count"]
        else None
    )

    monthly_ops = _mart("""
        SELECT year, month, SUM(shipment_count) AS shipment_count, SUM(perfect_order_count) AS perfect_order_count
        FROM mart_operations.operations_shipment_performance_by_warehouse_month
        WHERE destination_type <> 'warehouse'
        GROUP BY year, month
        ORDER BY year, month
    """)
    monthly_cases = _mart("""
        SELECT year, month, SUM(case_count) AS case_count
        FROM mart_operations.operations_service_case_by_type_channel_month
        GROUP BY year, month
        ORDER BY year, month
    """)
    perfect_order_trend = [
        {
            "label": _month_label(r["year"], r["month"]),
            "perfect_order_pct": r["perfect_order_count"] / r["shipment_count"]
            if r["shipment_count"]
            else None,
        }
        for r in monthly_ops
    ]
    case_volume_trend = [
        {"label": _month_label(r["year"], r["month"]), "case_count": r["case_count"]}
        for r in monthly_cases
    ]

    store_rows = _mart("""
        SELECT
            s.store_id, s.store_format, s.country_code,
            SUM(m.shipment_count) AS shipment_count,
            SUM(m.perfect_order_count) AS perfect_order_count,
            AVG(m.net_sales_eur) AS avg_monthly_net_sales_eur
        FROM mart_operations.operations_perfect_order_vs_sales_by_store_month AS m
        INNER JOIN core.dim_store AS s ON m.store_key = s.store_key
        GROUP BY s.store_id, s.store_format, s.country_code
        HAVING SUM(m.shipment_count) >= 5
    """)
    failure_vs_sales = [
        {
            "store_id": r["store_id"],
            "store_format": r["store_format"],
            "country_code": r["country_code"],
            "perfect_order_pct": r["perfect_order_count"] / r["shipment_count"],
            "avg_monthly_net_sales_eur": r["avg_monthly_net_sales_eur"],
        }
        for r in store_rows
    ]

    return {
        "kpis": kpis,
        "perfect_order_trend": perfect_order_trend,
        "case_volume_trend": case_volume_trend,
        "failure_vs_sales": failure_vs_sales,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
