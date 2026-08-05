"""EATP-021's Operational Forecasting dashboard -- FastAPI + Apache ECharts.

Same architecture precedent as EATP-016/017/020 (docs/adr/ADR-008,
ADR-015): this project's own output (`mart_operations.volume_forecast`,
written by the ML pipeline in ../src/) is not a metric the semantic layer
catalogs -- a model forecast, not a business KPI formula -- so the
dashboard reads `core` and `mart_operations` directly via DuckDB.
`docs/architecture/platform.md`: "Consumers read core and mart_* only."

Historical actuals and the recovered weekly/annual seasonality indices are
computed live from `core` at request time (same "scoped live query is
cheap" precedent as EATP-016/017's own dashboards), not read from the
pipeline's outputs/feature_panel.parquet cache -- that file is a training
artefact, not a serving contract.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-021
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.intraday import hourly_curve  # noqa: E402
from src.labour import PRODUCTIVITY_PER_LABOUR_HOUR, labour_hours_required  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402

HISTORICAL_DAYS_SHOWN = 90
TRAILING_BASELINE_DAYS = 28

# One live-query template per series_type, each returning (calendar_date, volume)
# for a single (series_key) -- mirrors ../src/features/panel.py's per-stream SQL,
# scoped to one series instead of the full grid.
_HISTORY_QUERY = {
    "store_txn": """
        select d.calendar_date, count(*) as volume
        from core.fact_sales_transaction f
        inner join core.dim_date d on f.date_key = d.date_key
        inner join core.dim_store s on f.store_key = s.store_key and s.is_current
        inner join core.dim_sales_channel c on f.sales_channel_key = c.sales_channel_key
        where f.store_key > 0 and c.channel_name = 'Store'
          and s.country_code || '_' || s.store_format = ?
          and d.calendar_date between ? and ?
        group by 1
    """,
    "warehouse_throughput": """
        select d.calendar_date, count(*) as volume
        from core.fact_shipment f
        inner join core.dim_date d on f.dispatch_date_key = d.date_key
        inner join core.dim_warehouse w on f.warehouse_key = w.warehouse_key and w.is_current
        where w.warehouse_id = ? and d.calendar_date between ? and ?
        group by 1
    """,
    "service_case": """
        select d.calendar_date, count(*) as volume
        from core.fact_service_case f
        inner join core.dim_date d on f.opened_date_key = d.date_key
        inner join core.dim_geography g on f.geography_key = g.geography_key
        where g.country_code = ? and d.calendar_date between ? and ?
        group by 1
    """,
}

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Operational Forecasting",
    description="EATP-021 -- daily operational volume forecast, 42-day horizon, three streams.",
    lifespan=lifespan,
)


def _query(sql: str, params: list | None = None) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql, params or [])
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def _mart_built() -> bool:
    tables = {
        r["table_name"]
        for r in _query(
            "select table_name from information_schema.tables where table_schema = 'mart_operations'"
        )
    }
    return "volume_forecast" in tables


@app.get("/api/meta")
def meta() -> dict:
    model_name = None
    if _mart_built():
        row = _query("select distinct model_name from mart_operations.volume_forecast")
        model_name = row[0]["model_name"] if row else None
    return {
        "history_start": str(HISTORY_START),
        "history_end": str(HISTORY_END),
        "model_name": model_name,
        "profile": "dev",
    }


@app.get("/api/series-options")
def series_options() -> dict:
    if not _mart_built():
        return {"store_txn": [], "warehouse_throughput": [], "service_case": []}
    rows = _query(
        "select distinct series_type, series_key, series_country, series_attr "
        "from mart_operations.volume_forecast order by series_type, series_key"
    )
    out: dict[str, list[dict]] = {"store_txn": [], "warehouse_throughput": [], "service_case": []}
    for r in rows:
        label = {
            "store_txn": f"{r['series_country']} · {r['series_attr']}",
            "warehouse_throughput": f"{r['series_key']} · {r['series_attr']} · {r['series_country']}",
            "service_case": r["series_country"],
        }[r["series_type"]]
        out[r["series_type"]].append(
            {"series_key": r["series_key"], "series_attr": r["series_attr"], "label": label}
        )
    return out


@app.get("/api/forecast")
def forecast(series_type: str, series_key: str) -> dict:
    hist_start = HISTORY_END - timedelta(days=HISTORICAL_DAYS_SHOWN)
    hist_rows = _query(_HISTORY_QUERY[series_type], [series_key, hist_start, HISTORY_END])
    hist_by_date = {r["calendar_date"]: r["volume"] for r in hist_rows}
    all_hist_dates = sorted(hist_by_date)
    historical = [hist_by_date[d] for d in all_hist_dates]

    forecast_rows = _query(
        """
        select d.calendar_date, m.horizon_days, m.forecast_volume, m.forecast_lower,
               m.forecast_upper, m.forecast_labour_hours, m.model_name
        from mart_operations.volume_forecast m
        inner join core.dim_date d on m.calendar_date_key = d.date_key
        where m.series_type = ? and m.series_key = ?
        order by m.horizon_days
        """,
        [series_type, series_key],
    )

    categories = [str(d) for d in all_hist_dates] + [str(r["calendar_date"]) for r in forecast_rows]
    hist_series = historical + [None] * len(forecast_rows)

    last_actual = historical[-1] if historical else None
    n_hist = len(historical)
    fc_series = [None] * max(n_hist - 1, 0)
    lo_series = [None] * max(n_hist - 1, 0)
    hi_series = [None] * max(n_hist - 1, 0)
    if n_hist:
        fc_series.append(last_actual)
        lo_series.append(None)
        hi_series.append(None)
    fc_series += [r["forecast_volume"] for r in forecast_rows]
    lo_series += [r["forecast_lower"] for r in forecast_rows]
    hi_series += [r["forecast_upper"] for r in forecast_rows]

    total_hours = sum(r["forecast_labour_hours"] for r in forecast_rows)
    total_volume = sum(r["forecast_volume"] for r in forecast_rows)

    return {
        "categories": categories,
        "historical": hist_series,
        "forecast": fc_series,
        "lower": lo_series,
        "upper": hi_series,
        "model_name": forecast_rows[0]["model_name"] if forecast_rows else None,
        "total_forecast_volume": total_volume if forecast_rows else None,
        "total_forecast_labour_hours": round(total_hours, 1) if forecast_rows else None,
        "trailing_avg_daily_volume": (sum(historical[-28:]) / len(historical[-28:]))
        if historical
        else None,
    }


@app.get("/api/capacity")
def capacity(series_type: str) -> dict:
    """Weekly capacity-risk Gantt: for every series of `series_type`, the
    42-day forecast horizon bucketed into 6 weekly bars, each colored by how
    far its average forecast labour-hours run above the series' own trailing
    28-day historical average -- the closest thing to a staffing signal this
    project can honestly produce without an FTE figure to plan against (see
    ../src/labour.py's header).
    """
    if not _mart_built():
        return {"rows": [], "tasks": []}

    series_rows = _query(
        "select distinct series_key, series_country, series_attr from mart_operations.volume_forecast "
        "where series_type = ? order by series_key",
        [series_type],
    )

    rows = []
    tasks = []
    hist_start = HISTORY_END - timedelta(days=TRAILING_BASELINE_DAYS)

    for s in series_rows:
        key, attr = s["series_key"], s["series_attr"]
        label = {
            "store_txn": f"{s['series_country']} · {attr}",
            "warehouse_throughput": f"{key} · {attr}",
            "service_case": s["series_country"],
        }[series_type]
        rows.append({"id": key, "name": label})

        hist_rows = _query(_HISTORY_QUERY[series_type], [key, hist_start, HISTORY_END])
        trailing_avg_volume = (
            sum(r["volume"] for r in hist_rows) / len(hist_rows) if hist_rows else 0.0
        )
        trailing_avg_hours = labour_hours_required(trailing_avg_volume, series_type, attr)

        fc_rows = _query(
            """
            select d.calendar_date, m.horizon_days, m.forecast_labour_hours
            from mart_operations.volume_forecast m
            inner join core.dim_date d on m.calendar_date_key = d.date_key
            where m.series_type = ? and m.series_key = ?
            order by m.horizon_days
            """,
            [series_type, key],
        )
        for week in range(6):
            week_rows = fc_rows[week * 7 : week * 7 + 7]
            if not week_rows:
                continue
            avg_hours = sum(r["forecast_labour_hours"] for r in week_rows) / len(week_rows)
            ratio = avg_hours / trailing_avg_hours if trailing_avg_hours else 1.0
            if ratio >= 1.35:
                color, risk = "#DC2626", "high"
            elif ratio >= 1.15:
                color, risk = "#B45309", "elevated"
            else:
                color, risk = "#16A34A", "normal"
            tasks.append(
                {
                    "rowId": key,
                    "name": f"{label} · wk{week + 1} · {risk} ({avg_hours:.0f}h/day avg)",
                    "start": str(week_rows[0]["calendar_date"]),
                    "end": str(week_rows[-1]["calendar_date"]),
                    "color": color,
                }
            )

    return {"rows": rows, "tasks": tasks}


@app.get("/api/seasonality")
def seasonality(series_type: str, series_key: str) -> dict:
    """Weekly (day-of-week) and annual (month-of-year) seasonality indices,
    recovered from actuals -- value / series mean -- so the dashboard shows
    what the model was actually trained to learn, not just restates
    `docs/engineering/synthetic-data.md`'s documented generator parameters.
    """
    rows = _query(_HISTORY_QUERY[series_type], [series_key, HISTORY_START, HISTORY_END])
    if not rows:
        return {"dow_index": [], "month_index": []}
    mean_volume = sum(r["volume"] for r in rows) / len(rows)

    dow_totals: dict[int, list[float]] = {}
    month_totals: dict[int, list[float]] = {}
    for r in rows:
        dow = r["calendar_date"].isoweekday()
        month = r["calendar_date"].month
        dow_totals.setdefault(dow, []).append(r["volume"])
        month_totals.setdefault(month, []).append(r["volume"])

    dow_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    dow_index = [
        {
            "label": dow_labels[d - 1],
            "index": (sum(v) / len(v)) / mean_volume if mean_volume else None,
        }
        for d, v in sorted(dow_totals.items())
    ]
    month_index = [
        {"label": m, "index": (sum(v) / len(v)) / mean_volume if mean_volume else None}
        for m, v in sorted(month_totals.items())
    ]
    return {"dow_index": dow_index, "month_index": month_index}


@app.get("/api/intraday")
def intraday(store_format: str) -> dict:
    curve = hourly_curve(store_format)
    return {"hours": sorted(curve), "share": [curve[h] for h in sorted(curve)]}


@app.get("/api/labour-rates")
def labour_rates() -> dict:
    return PRODUCTIVITY_PER_LABOUR_HOUR


@app.get("/api/accuracy")
def accuracy() -> dict:
    summary_path = PROJECT_DIR / "outputs" / "backtest_summary.csv"
    if not summary_path.exists():
        return {"available": False}

    cur = _state["con"].cursor()
    rows_result = cur.execute(f"select * from read_csv_auto('{summary_path}')")
    columns = [d[0] for d in rows_result.description]
    rows = [dict(zip(columns, row, strict=True)) for row in rows_result.fetchall()]

    overall = [r for r in rows if r["series_type"] == "ALL" and r["horizon"] == 0]
    by_type = [r for r in rows if r["series_type"] != "ALL" and r["horizon"] == 0]
    by_horizon = [r for r in rows if r["series_type"] == "ALL" and r["horizon"] != 0]

    series_types = sorted({r["series_type"] for r in by_type})
    horizons = sorted({r["horizon"] for r in by_horizon})
    models = sorted({r["model"] for r in rows})

    return {
        "available": True,
        "overall": overall,
        "models": models,
        "series_types": series_types,
        "horizons": horizons,
        "by_type": by_type,
        "by_horizon": by_horizon,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
