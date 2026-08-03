"""EATP-017's Demand Prediction dashboard -- FastAPI + Apache ECharts.

Same architecture precedent as EATP-016: `mart_forecast.demand_sku_
location_week` (this project's own ML output) and `core` are read directly
via DuckDB, never through the semantic layer (a demand forecast is a model
output, not a governed business metric). See
docs/architecture/platform.md: "Consumers read core and mart_* only."

Historical weekly demand for the heatmap is a live, lightweight query
against `core.fact_sales_line` (raw `sold_quantity`, not the pipeline's
own censoring-corrected `corrected_demand`) -- good enough for a display
cell, and avoids re-running the full features/panel.py correction pipeline
on every request just to render a chart. The dashboard's caption says so.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-017
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402

HISTORICAL_WEEKS_SHOWN = 10
TOP_N_PRODUCTS = 20

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Demand Prediction",
    description="EATP-017 -- SKU-store-week demand forecast, 4-week horizon.",
    lifespan=lifespan,
)


def _query(sql: str, params: list | None = None) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql, params or [])
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def _mart_forecast_built() -> bool:
    schemas = {
        r["table_schema"]
        for r in _query("select distinct table_schema from information_schema.tables")
    }
    return "mart_forecast" in schemas


@app.get("/api/meta")
def meta() -> dict:
    model_name = None
    if _mart_forecast_built():
        rows = _query("select distinct model_name from mart_forecast.demand_sku_location_week")
        model_name = rows[0]["model_name"] if rows else None
    return {
        "history_start": str(HISTORY_START),
        "history_end": str(HISTORY_END),
        "model_name": model_name,
        "profile": "dev",
    }


@app.get("/api/series-options")
def series_options() -> dict:
    stores = _query("""
        select store_key, store_id, store_format, country_code
        from core.dim_store
        where is_current and store_key > 0
        order by store_id
    """)
    categories = _query("""
        select distinct category from core.dim_product where category is not null order by category
    """)
    return {
        "stores": [
            {
                "store_key": str(s["store_key"]),
                "label": f"{s['store_id']} · {s['store_format']} · {s['country_code']}",
            }
            for s in stores
        ],
        "categories": [c["category"] for c in categories],
    }


@app.get("/api/heatmap")
def heatmap(store_key: int, category: str) -> dict:
    # week_start_date must come from the full dim_date spine (every ISO
    # week's own Monday), never from MIN(calendar_date) over only the days
    # with a sale -- different products sell on different days within the
    # same ISO week, so that would give each product a different, made-up
    # "week start" for what is really the same week (same bug found and
    # fixed in EATP-016's /api/forecast; see that project's README.md).
    weekly_rows = _query(
        """
        with weekly as (
            select
                p.product_id, p.product_name,
                d.iso_year, d.iso_week,
                sum(f.sold_quantity) as sold_quantity
            from core.fact_sales_line f
            inner join core.dim_date d on f.date_key = d.date_key
            inner join core.dim_product p on f.product_key = p.product_key
            where f.store_key = ? and p.category = ?
            group by 1, 2, 3, 4
        ),
        top_products as (
            select product_id, product_name, sum(sold_quantity) as total
            from weekly
            group by 1, 2
            order by total desc
            limit ?
        ),
        week_spine as (
            select iso_year, iso_week, min(calendar_date) as week_start_date
            from core.dim_date
            group by 1, 2
        )
        select w.product_id, tp.product_name, ws.week_start_date, w.sold_quantity
        from weekly w
        inner join top_products tp on w.product_id = tp.product_id
        inner join week_spine ws on w.iso_year = ws.iso_year and w.iso_week = ws.iso_week
        order by tp.total desc, ws.week_start_date
        """,
        [store_key, category, TOP_N_PRODUCTS],
    )

    products: list[str] = []
    product_names: dict[str, str] = {}
    for r in weekly_rows:
        if r["product_id"] not in product_names:
            product_names[r["product_id"]] = r["product_name"]
            products.append(r["product_id"])

    all_weeks = sorted({r["week_start_date"] for r in weekly_rows})
    hist_weeks = all_weeks[-HISTORICAL_WEEKS_SHOWN:]
    hist_week_set = set(hist_weeks)
    demand_by_cell: dict[tuple[str, object], float] = {
        (r["product_id"], r["week_start_date"]): float(r["sold_quantity"])
        for r in weekly_rows
        if r["week_start_date"] in hist_week_set
    }

    forecast_rows = []
    if products and _mart_forecast_built():
        placeholders = ",".join("?" for _ in products)
        forecast_rows = _query(
            f"""
            select m.product_id, d.calendar_date as week_start_date, m.forecast_demand_units
            from mart_forecast.demand_sku_location_week m
            inner join core.dim_date d on m.week_start_date_key = d.date_key
            where m.store_key = ? and m.product_id in ({placeholders})
            order by m.horizon_weeks
            """,
            [store_key, *products],
        )
    forecast_weeks = sorted({r["week_start_date"] for r in forecast_rows})
    forecast_by_cell = {
        (r["product_id"], r["week_start_date"]): r["forecast_demand_units"] for r in forecast_rows
    }

    week_labels = [str(w) for w in hist_weeks] + [str(w) for w in forecast_weeks]
    cells = []
    for yi, pid in enumerate(products):
        for xi, w in enumerate(hist_weeks):
            cells.append([xi, yi, round(demand_by_cell.get((pid, w), 0.0), 1)])
        for xj, w in enumerate(forecast_weeks):
            value = forecast_by_cell.get((pid, w))
            if value is not None:
                cells.append([len(hist_weeks) + xj, yi, round(value, 1)])

    return {
        "week_labels": week_labels,
        "n_historical_weeks": len(hist_weeks),
        "products": [{"product_id": pid, "product_name": product_names[pid]} for pid in products],
        "cells": cells,
    }


@app.get("/api/accuracy")
def accuracy() -> dict:
    summary_path = PROJECT_DIR / "outputs" / "backtest_summary.csv"
    if not summary_path.exists():
        return {"available": False}
    cur = _state["con"].cursor()
    rows_result = cur.execute(f"select * from read_csv_auto('{summary_path}')")
    columns = [d[0] for d in rows_result.description]
    rows = [dict(zip(columns, row, strict=True)) for row in rows_result.fetchall()]

    overall = [r for r in rows if r["is_promo_week"] == "ALL" and r["horizon"] == 0]
    by_promo = [r for r in rows if r["is_promo_week"] != "ALL" and r["horizon"] == 0]
    by_horizon = [r for r in rows if r["is_promo_week"] == "ALL" and r["horizon"] != 0]
    horizons = sorted({r["horizon"] for r in by_horizon})
    models = sorted({r["model"] for r in rows})

    return {
        "available": True,
        "overall": overall,
        "by_promo": by_promo,
        "by_horizon": by_horizon,
        "horizons": horizons,
        "models": models,
    }


@app.get("/api/promo-uplift")
def promo_uplift() -> dict:
    path = PROJECT_DIR / "outputs" / "promo_uplift_by_category.csv"
    if not path.exists():
        return {"available": False}
    cur = _state["con"].cursor()
    rows_result = cur.execute(f"select * from read_csv_auto('{path}')")
    columns = [d[0] for d in rows_result.description]
    rows = [dict(zip(columns, row, strict=True)) for row in rows_result.fetchall()]
    return {"available": True, "rows": rows}


@app.get("/api/calibration")
def calibration() -> dict:
    path = PROJECT_DIR / "outputs" / "calibration.csv"
    if not path.exists():
        return {"available": False}
    cur = _state["con"].cursor()
    rows_result = cur.execute(f"select * from read_csv_auto('{path}')")
    columns = [d[0] for d in rows_result.description]
    rows = [dict(zip(columns, row, strict=True)) for row in rows_result.fetchall()]
    return {"available": True, "rows": rows}


app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
