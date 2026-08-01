"""EATP-009's Inventory Intelligence dashboard -- FastAPI + Apache ECharts.

Same architecture as EATP-008 (docs/adr/ADR-008, ADR-015): every KPI and
dimensional breakdown that the semantic layer already exposes calls
bramvel_platform.semantic.engine.resolver.resolve() directly, never a
reimplemented formula.

Three views need row-level detail the semantic layer's grouped-aggregate
API cannot produce (a category x country intensity grid, a days-of-supply
histogram, a ranked list of specific excess SKU-locations) -- for those,
this app reads `mart_inventory` directly, per docs/architecture/platform.md
("Consumption ... mart_<domain>: domain-specific aggregates and wide tables
for BI"). Every such query is a plain read of columns the mart already
computed (days_of_supply, is_excess, abc_class); no formula is
reimplemented here either.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-009
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

# docs/business/parameters.md: history is 2021-01-01..2025-12-31. Inventory
# position/value are semi-additive "as of" figures, so the KPI row reads the
# last snapshot month of the history rather than summing a period; turnover
# and rate metrics use the full FY2025 for a stable annual figure.
HISTORY_START = "2021-01-01"
HISTORY_END = "2025-12-31"
CURRENT_FY_START = "2025-01-01"
CURRENT_FY_END = "2025-12-31"
LATEST_SNAPSHOT_MONTH_START = "2025-12-01"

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
    title="Bramvel Inventory Intelligence",
    description="EATP-009 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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


_LATEST_SNAPSHOT_DATE_KEY_SQL = (
    "(SELECT MAX(date_key) FROM mart_inventory.inventory_weekly_position_by_sku_location)"
)


@app.get("/api/network-position")
def network_position() -> dict:
    kpis = {
        "on_hand_units": _scalar(
            "on_hand_units",
            period_start=LATEST_SNAPSHOT_MONTH_START,
            period_end=HISTORY_END,
        ),
        "inventory_value": _scalar(
            "inventory_value",
            period_start=LATEST_SNAPSHOT_MONTH_START,
            period_end=HISTORY_END,
        ),
        "inventory_turnover": _scalar(
            "inventory_turnover", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "days_of_inventory": _scalar(
            "days_of_inventory", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "in_stock_rate_pct": _scalar(
            "in_stock_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    heatmap_rows = _mart(f"""
        SELECT
            p.category,
            COALESCE(s.country_code, w.country_code) AS country_code,
            SUM(m.on_hand_value_eur) AS inventory_value_eur
        FROM mart_inventory.inventory_weekly_position_by_sku_location AS m
        INNER JOIN core.dim_product AS p ON m.product_key = p.product_key
        LEFT JOIN core.dim_store AS s ON m.store_key = s.store_key
        LEFT JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        WHERE m.date_key = {_LATEST_SNAPSHOT_DATE_KEY_SQL}
            AND COALESCE(s.country_code, w.country_code) IS NOT NULL
        GROUP BY p.category, COALESCE(s.country_code, w.country_code)
    """)

    by_country_rows = _resolve(
        "inventory_value",
        dimensions=["store.country_code"],
        period_start=LATEST_SNAPSHOT_MONTH_START,
        period_end=HISTORY_END,
    )
    by_country = sorted(
        (
            {"country": r["store_country_code"], "inventory_value": r["inventory_value"]}
            for r in by_country_rows
            if r["store_country_code"] is not None and r["inventory_value"]
        ),
        key=lambda r: r["inventory_value"],
        reverse=True,
    )

    return {
        "profile": "dev (scale factor 0.001)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "heatmap": heatmap_rows,
        "by_country": by_country,
    }


@app.get("/api/availability")
def availability() -> dict:
    kpis = {
        "stockout_rate_pct": _scalar(
            "stockout_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "in_stock_rate_pct": _scalar(
            "in_stock_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    monthly_rows = _resolve(
        "stockout_rate_pct",
        dimensions=["date.year", "date.month"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    monthly_trend = sorted(
        (
            {
                "year": int(r["date_year"]),
                "month": int(r["date_month"]),
                "stockout_rate_pct": r["stockout_rate_pct"],
            }
            for r in monthly_rows
        ),
        key=lambda r: (r["year"], r["month"]),
    )

    by_format_rows = _resolve(
        "in_stock_rate_pct",
        dimensions=["store.store_format"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    by_format = sorted(
        (
            {"format": r["store_store_format"], "in_stock_rate_pct": r["in_stock_rate_pct"]}
            for r in by_format_rows
            if r["store_store_format"] not in (None, "Unknown", "Not Applicable")
        ),
        key=lambda r: r["in_stock_rate_pct"],
        reverse=True,
    )

    return {"kpis": kpis, "monthly_trend": monthly_trend, "by_format": by_format}


@app.get("/api/excess-and-slow-movers")
def excess_and_slow_movers() -> dict:
    kpis = {
        "excess_inventory_value": _scalar(
            "excess_inventory_value", period_start=HISTORY_END, period_end=HISTORY_END
        ),
    }

    aging_rows = _mart(f"""
        SELECT
            CASE
                WHEN days_of_supply IS NULL THEN 'no_sales_data'
                WHEN days_of_supply <= 30 THEN '0-30'
                WHEN days_of_supply <= 60 THEN '30-60'
                WHEN days_of_supply <= 90 THEN '60-90'
                WHEN days_of_supply <= 180 THEN '90-180'
                ELSE '180+'
            END AS bucket,
            COUNT(*) AS sku_location_count,
            SUM(on_hand_value_eur) AS inventory_value_eur
        FROM mart_inventory.inventory_weekly_position_by_sku_location
        WHERE date_key = {_LATEST_SNAPSHOT_DATE_KEY_SQL}
        GROUP BY 1
    """)
    bucket_order = {"0-30": 0, "30-60": 1, "60-90": 2, "90-180": 3, "180+": 4, "no_sales_data": 5}
    aging_rows.sort(key=lambda r: bucket_order[r["bucket"]])

    abc_summary = _mart("""
        SELECT
            abc_class,
            COUNT(*) AS sku_count,
            SUM(net_sales_amount_eur) AS net_sales_amount_eur
        FROM mart_inventory.inventory_abc_classification_by_sku
        GROUP BY 1
        ORDER BY 1
    """)

    slow_movers = _mart(f"""
        SELECT
            p.product_id,
            p.product_name,
            p.category,
            a.abc_class,
            CASE WHEN m.store_key > 0 THEN s.store_id ELSE w.warehouse_id END AS location_id,
            m.on_hand_quantity,
            m.on_hand_value_eur,
            m.days_of_supply
        FROM mart_inventory.inventory_weekly_position_by_sku_location AS m
        INNER JOIN core.dim_product AS p ON m.product_key = p.product_key
        LEFT JOIN mart_inventory.inventory_abc_classification_by_sku AS a
            ON m.product_key = a.product_key
        LEFT JOIN core.dim_store AS s ON m.store_key = s.store_key
        LEFT JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        WHERE m.date_key = {_LATEST_SNAPSHOT_DATE_KEY_SQL} AND m.is_excess
        ORDER BY m.on_hand_value_eur DESC
        LIMIT 15
    """)

    return {
        "kpis": kpis,
        "aging_buckets": aging_rows,
        "abc_summary": abc_summary,
        "slow_movers": slow_movers,
    }


@app.get("/api/shrinkage")
def shrinkage() -> dict:
    kpis = {
        "shrinkage_pct": _scalar(
            "shrinkage_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    monthly_rows = _resolve(
        "shrinkage_pct",
        dimensions=["date.year", "date.month"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    monthly_trend = sorted(
        (
            {
                "year": int(r["date_year"]),
                "month": int(r["date_month"]),
                "shrinkage_pct": r["shrinkage_pct"],
            }
            for r in monthly_rows
        ),
        key=lambda r: (r["year"], r["month"]),
    )

    by_country_rows = _resolve(
        "shrinkage_pct",
        dimensions=["store.country_code"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    by_country = sorted(
        (
            {"country": r["store_country_code"], "shrinkage_pct": r["shrinkage_pct"]}
            for r in by_country_rows
            if r["store_country_code"] is not None and r["shrinkage_pct"] is not None
        ),
        key=lambda r: r["shrinkage_pct"],
        reverse=True,
    )

    return {"kpis": kpis, "monthly_trend": monthly_trend, "by_country": by_country}


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
