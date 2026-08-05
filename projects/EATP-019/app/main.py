"""EATP-019's Inventory Optimization dashboard -- FastAPI + Apache ECharts.

Reads mart_inventory.replenishment_policy (this project's own mart) and
this project's own outputs/simulation_curve.csv directly -- a replenishment
policy is a model output applied on top of EATP-017's forecast, not a
governed semantic-layer metric, same precedent EATP-016/017/018 set for
their own dashboards. docs/architecture/platform.md's "Consumers read core
and mart_* only" still holds for the mart itself.

visualization-guide.md's EATP-019 mapping: "Primary: bubble chart, one
bubble per SKU, sized/positioned by value, turnover, risk, inventory" --
mapped here as: size = current inventory value, x = inventory turnover
(kpi-catalog.md's own formula, COGS / Average Inventory Value, annualised,
applied at SKU-store instead of the catalog's period grain), y = stockout
risk (how much of the reorder point is currently unmet), color = ABC class
(the module palette's inventory-class dimension) -- covering all four
named channels.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-019
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
OUTPUT_DIR = PROJECT_DIR / "outputs"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402

TOP_N_BUBBLES = 150

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Inventory Optimization",
    description="EATP-019 -- Safety stock, reorder point and order quantity per SKU-store.",
    lifespan=lifespan,
)


def _query(sql: str, params: list | None = None) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql, params or [])
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def _mart_built() -> bool:
    schemas = {
        r["table_schema"]
        for r in _query("select distinct table_schema from information_schema.tables")
    }
    if "mart_inventory" not in schemas:
        return False
    tables = {
        r["table_name"]
        for r in _query(
            "select table_name from information_schema.tables where table_schema = 'mart_inventory'"
        )
    }
    return "replenishment_policy" in tables


def _read_output_csv(name: str) -> list[dict]:
    path = OUTPUT_DIR / name
    if not path.exists():
        return []
    cur = _state["con"].cursor()
    result = cur.execute(f"select * from read_csv_auto('{path}')")
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


@app.get("/api/meta")
def meta() -> dict:
    built = _mart_built()
    summary = None
    if built:
        rows = _query("""
            select
                count(*) as n_series,
                count(distinct store_key) as n_stores,
                count(distinct product_key) as n_products,
                sum(safety_stock_value_eur) as total_safety_stock_value_eur,
                sum(reorder_point_value_eur) as total_reorder_point_value_eur,
                sum(on_hand_value_eur) as total_on_hand_value_eur,
                avg(case when lead_time_source = 'own' then 1.0 else 0.0 end) as own_lead_time_share,
                sum(case when order_quantity_units > 0 then 1 else 0 end) as n_needing_reorder
            from mart_inventory.replenishment_policy
        """)
        summary = rows[0]
    curve = _read_output_csv("simulation_curve.csv")
    return {
        "available": built,
        "history_start": str(HISTORY_START),
        "history_end": str(HISTORY_END),
        "profile": "dev",
        "summary": summary,
        "simulation_available": bool(curve),
    }


@app.get("/api/series-options")
def series_options() -> dict:
    stores = _query("""
        select store_key, store_id, store_format, country_code
        from core.dim_store
        where is_current and store_key > 0
        order by store_id
    """)
    return {
        "stores": [
            {
                "store_key": str(s["store_key"]),
                "label": f"{s['store_id']} · {s['store_format']} · {s['country_code']}",
            }
            for s in stores
        ],
    }


@app.get("/api/bubble")
def bubble(store_key: int) -> dict:
    trailing_start = HISTORY_END.replace(year=HISTORY_END.year - 1)
    rows = _query(
        """
        with cogs_trailing_12mo as (
            select f.product_key, f.store_key, sum(f.cost_amount_eur) as cogs_eur
            from core.fact_sales_line f
            inner join core.dim_date d on f.date_key = d.date_key
            where f.store_key = ? and d.calendar_date between ? and ?
            group by 1, 2
        )
        select
            p.product_key,
            p.product_id,
            p.category,
            p.abc_class,
            p.on_hand_quantity,
            p.on_hand_value_eur,
            p.reorder_point_units,
            p.order_quantity_units,
            p.safety_stock_units,
            coalesce(c.cogs_eur, 0.0) as cogs_trailing_12mo_eur
        from mart_inventory.replenishment_policy p
        left join cogs_trailing_12mo c
            on p.product_key = c.product_key and p.store_key = c.store_key
        where p.store_key = ?
        order by p.on_hand_value_eur desc nulls last
        limit ?
        """,
        [store_key, trailing_start, HISTORY_END, store_key, TOP_N_BUBBLES],
    )

    points = []
    for r in rows:
        inventory_value = r["on_hand_value_eur"] or 0.0
        # kpi-catalog.md Inventory Turnover: COGS / Average Inventory Value,
        # annualised. This trailing-12mo COGS already covers a full year,
        # so no further scaling is needed; guarded against a zero-value
        # denominator (out-of-stock SKU) rather than dividing by it.
        turnover = r["cogs_trailing_12mo_eur"] / inventory_value if inventory_value > 0 else 0.0
        rop = r["reorder_point_units"] or 0.0
        risk = min(r["order_quantity_units"] / rop, 1.0) if rop > 0 else 0.0
        points.append(
            {
                "product_id": r["product_id"],
                "category": r["category"],
                "abc_class": r["abc_class"],
                "x": round(turnover, 2),
                "y": round(risk, 3),
                "size": round(inventory_value, 2),
                "on_hand_quantity": r["on_hand_quantity"],
                "reorder_point_units": round(rop, 1),
                "order_quantity_units": round(r["order_quantity_units"] or 0.0, 1),
            }
        )
    return {"available": bool(points), "points": points}


@app.get("/api/simulation-curve")
def simulation_curve() -> dict:
    rows = _read_output_csv("simulation_curve.csv")
    return {"available": bool(rows), "rows": rows}


@app.get("/api/reorder-list")
def reorder_list(store_key: int, limit: int = 25) -> dict:
    rows = _query(
        """
        select
            product_id, category, abc_class,
            on_hand_quantity, reorder_point_units, order_quantity_units,
            round(order_quantity_units * standard_cost_eur, 2) as order_value_eur
        from mart_inventory.replenishment_policy
        where store_key = ? and order_quantity_units > 0
        order by order_value_eur desc
        limit ?
        """,
        [store_key, limit],
    )
    return {"available": bool(rows), "rows": rows}


app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
