"""EATP-016's Sales Forecasting dashboard -- FastAPI + Apache ECharts.

Same architecture precedent as EATP-008..015 (docs/adr/ADR-008, ADR-015):
this project's own output (`mart_forecast.forecast_sales_weekly_by_
store_category`, written by the ML pipeline in ../src/) is not a metric the
semantic layer catalogs -- a model forecast, not a business KPI formula --
so the dashboard reads `core` and `mart_forecast` directly via DuckDB, the
same precedent EATP-009/010/015 set for views the semantic resolver cannot
produce. See docs/architecture/platform.md: "Consumers read core and
mart_* only."

Historical weekly net sales for the chart are computed live from
core.fact_sales_line at request time (same query shape as
../src/features/panel.py's fetch_raw_weekly, scoped to one store/category
pair) rather than reading the pipeline's own outputs/feature_panel.parquet
cache -- that file is a training artefact, not a serving contract, and a
scoped live query over one series is cheap.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-016
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402

HISTORICAL_WEEKS_SHOWN = 26

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Sales Forecasting",
    description="EATP-016 -- store-category-week net sales forecast, 13-week horizon.",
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
        model_row = _query(
            "select distinct model_name from mart_forecast.forecast_sales_weekly_by_store_category"
        )
        model_name = model_row[0]["model_name"] if model_row else None
    return {
        "history_start": str(HISTORY_START),
        "history_end": str(HISTORY_END),
        "model_name": model_name,
        "profile": "dev",
    }


@app.get("/api/series-options")
def series_options() -> dict:
    # store_key > 0 excludes the -1 (Unknown) / -2 (Not Applicable) special
    # members, which are also flagged is_current -- this project forecasts
    # real stores only (docs/domains/sales.md: store_key = -2 marks pure
    # e-commerce lines), same scoping as src/features/panel.py's query.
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
                # str, not int: store_key is a 64-bit hash (see
                # bramvel_platform/lib -- surrogate keys are unbounded
                # BIGINT) that regularly exceeds JavaScript's
                # Number.MAX_SAFE_INTEGER. A bare JSON number gets rounded
                # by the browser's JSON.parse, silently corrupting the key
                # before it ever reaches the <option value>. A string is
                # never coerced to a JS Number, so it survives intact
                # through the dropdown and the /api/forecast query param
                # (FastAPI parses it back to Python's arbitrary-precision
                # int server-side, so nothing is lost there either).
                "store_key": str(s["store_key"]),
                "label": f"{s['store_id']} · {s['store_format']} · {s['country_code']}",
            }
            for s in stores
        ],
        "categories": [c["category"] for c in categories],
    }


@app.get("/api/forecast")
def forecast(store_key: int, category: str) -> dict:
    # week_start_date must come from the full dim_date spine (every ISO
    # week's own Monday), never from MIN(calendar_date) over only the days
    # with a sale -- a store that sold nothing on a week's Monday would
    # otherwise misreport that week's start as a later day, breaking the
    # weekly spacing every other date in this project assumes. Same
    # week-spine join ../src/features/panel.py's build_week_spine uses.
    historical_rows = _query(
        """
        with weekly as (
            select
                d.iso_year, d.iso_week, sum(f.net_sales_amount_eur) as net_sales_amount_eur
            from core.fact_sales_line f
            inner join core.dim_date d on f.date_key = d.date_key
            inner join core.dim_product p on f.product_key = p.product_key
            where f.store_key = ? and p.category = ?
            group by 1, 2
        ),
        week_spine as (
            select iso_year, iso_week, min(calendar_date) as week_start_date
            from core.dim_date
            group by 1, 2
        )
        select ws.week_start_date, w.net_sales_amount_eur
        from weekly w
        inner join week_spine ws on w.iso_year = ws.iso_year and w.iso_week = ws.iso_week
        order by ws.week_start_date desc
        limit ?
        """,
        [store_key, category, HISTORICAL_WEEKS_SHOWN],
    )
    historical_rows.reverse()

    forecast_rows = _query(
        """
        select
            m.horizon_weeks, d.calendar_date as week_start_date,
            m.forecast_net_sales_amount_eur, m.forecast_lower_eur, m.forecast_upper_eur,
            m.model_name
        from mart_forecast.forecast_sales_weekly_by_store_category m
        inner join core.dim_date d on m.week_start_date_key = d.date_key
        where m.store_key = ? and m.category = ?
        order by m.horizon_weeks
        """,
        [store_key, category],
    )

    categories = [str(r["week_start_date"]) for r in historical_rows] + [
        str(r["week_start_date"]) for r in forecast_rows
    ]
    historical = [r["net_sales_amount_eur"] for r in historical_rows] + [None] * len(forecast_rows)

    last_actual = historical_rows[-1]["net_sales_amount_eur"] if historical_rows else None
    n_hist = len(historical_rows)
    forecast_series = [None] * max(n_hist - 1, 0)
    lower_series = [None] * max(n_hist - 1, 0)
    upper_series = [None] * max(n_hist - 1, 0)
    if n_hist:
        forecast_series.append(last_actual)
        lower_series.append(None)
        upper_series.append(None)
    forecast_series += [r["forecast_net_sales_amount_eur"] for r in forecast_rows]
    lower_series += [r["forecast_lower_eur"] for r in forecast_rows]
    upper_series += [r["forecast_upper_eur"] for r in forecast_rows]

    total_forecast = sum(r["forecast_net_sales_amount_eur"] for r in forecast_rows)
    trailing_13 = (
        sum(r["net_sales_amount_eur"] for r in historical_rows[-13:]) if historical_rows else None
    )

    return {
        "categories": categories,
        "historical": historical,
        "forecast": forecast_series,
        "lower": lower_series,
        "upper": upper_series,
        "model_name": forecast_rows[0]["model_name"] if forecast_rows else None,
        "total_forecast_13w_eur": total_forecast if forecast_rows else None,
        "avg_weekly_forecast_eur": total_forecast / len(forecast_rows) if forecast_rows else None,
        "trailing_13w_actual_eur": trailing_13,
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

    overall = [r for r in rows if r["category"] == "ALL" and r["horizon"] == 0]
    by_category = [r for r in rows if r["category"] != "ALL" and r["horizon"] == 0]
    by_horizon = [r for r in rows if r["category"] == "ALL" and r["horizon"] != 0]

    categories = sorted({r["category"] for r in by_category})
    horizons = sorted({r["horizon"] for r in by_horizon})
    models = sorted({r["model"] for r in rows})

    return {
        "available": True,
        "overall": overall,
        "models": models,
        "categories": categories,
        "horizons": horizons,
        "by_category": by_category,
        "by_horizon": by_horizon,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
