"""EATP-008's Sales Intelligence dashboard -- FastAPI + Apache ECharts.

Per docs/adr/ADR-015-replace-powerbi-with-echarts.md, every BI project's
presentation layer is a FastAPI-served ECharts frontend, verified with the
same Playwright screenshot step as EATP-003/004/006/007 -- a real,
final-output verification, not an approximation of one.

This app never reimplements a metric formula: every number below comes from
bramvel_platform.semantic.engine.resolver.resolve() -- the exact function
bramvel_platform.semantic.api.app's POST /query calls -- so it is "just
another consumer" of the semantic layer, per docs/adr/
ADR-008-the-semantic-layer-owns-metric-definitions.md. It does not read
mart_sales at all: the semantic layer resolves every metric from `core`
directly, independently reconciled to the mart's own totals (see
docs/model.md and the mart's own dbt reconciliation tests) -- there is
nothing this app needs from the mart that the semantic layer doesn't
already provide correctly.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-008
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

# docs/business/parameters.md: history is 2021-01-01..2025-12-31, "current
# date for analysis" 2025-12-31. FY2025 is therefore both the latest full
# year and this dataset's "today" for period-to-date / prior-year framing.
HISTORY_START = "2021-01-01"
HISTORY_END = "2025-12-31"
CURRENT_FY_START = "2025-01-01"
CURRENT_FY_END = "2025-12-31"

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
    title="Bramvel Sales Intelligence",
    description="EATP-008 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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
    # A fresh cursor per call, not the shared connection directly: FastAPI
    # runs each sync endpoint in its own threadpool thread, and one page's
    # Promise.all fires five requests concurrently -- DuckDBPyConnection is
    # not safe to execute() from multiple threads at once (cursor() gives an
    # independent, thread-safe handle onto the same open database).
    return resolve(_state["con"].cursor(), request, _state["registry"])


def _scalar(metric: str, **kwargs) -> float | None:
    rows = _resolve(metric, **kwargs)
    return rows[0][metric] if rows else None


@app.get("/api/executive-summary")
def executive_summary() -> dict:
    kpis = {
        "net_sales": _scalar("net_sales", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "gross_margin_pct": _scalar(
            "gross_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "transactions": _scalar(
            "transactions", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "average_ticket": _scalar(
            "average_ticket", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "units_sold": _scalar(
            "units_sold", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "sales_growth_pct": _scalar(
            "sales_growth_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    # Like-for-Like resolves per store (docs/model.md: the semantic layer's
    # computed metric returns one row per eligible store, not a single
    # blended figure) -- presented here as a simple average across eligible
    # stores, using only the ratios the semantic layer itself computed.
    lfl_rows = _resolve(
        "like_for_like_sales_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
    )
    lfl_values = [
        r["like_for_like_sales_pct"] for r in lfl_rows if r["like_for_like_sales_pct"] is not None
    ]
    kpis["like_for_like_sales_pct"] = sum(lfl_values) / len(lfl_values) if lfl_values else None
    kpis["like_for_like_eligible_stores"] = len(lfl_rows)

    monthly_rows = _resolve(
        "net_sales",
        dimensions=["date.year", "date.month"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    monthly_trend = sorted(
        (
            {
                "year": int(r["date_year"]),
                "month": int(r["date_month"]),
                "net_sales": r["net_sales"],
            }
            for r in monthly_rows
        ),
        key=lambda r: (r["year"], r["month"]),
    )

    return {
        "profile": "dev (scale factor 0.001)",
        "current_year": 2025,
        "kpis": kpis,
        "monthly_trend": monthly_trend,
    }


@app.get("/api/product-performance")
def product_performance() -> dict:
    sales_rows = _resolve(
        "net_sales",
        dimensions=["product.category"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    margin_rows = _resolve(
        "gross_margin_pct",
        dimensions=["product.category"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    margin_by_category = {r["product_category"]: r["gross_margin_pct"] for r in margin_rows}

    categories = sorted(
        (
            {
                "category": r["product_category"],
                "net_sales": r["net_sales"],
                "gross_margin_pct": margin_by_category.get(r["product_category"]),
            }
            for r in sales_rows
        ),
        key=lambda r: r["net_sales"],
        reverse=True,
    )
    return {"categories": categories}


@app.get("/api/store-performance")
def store_performance() -> dict:
    by_country = _resolve(
        "net_sales",
        dimensions=["store.country_code"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    by_format = _resolve(
        "net_sales",
        dimensions=["store.store_format"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    by_country = sorted(
        (
            {"country": r["store_country_code"], "net_sales": r["net_sales"]}
            for r in by_country
            if r["store_country_code"] is not None
        ),
        key=lambda r: r["net_sales"],
        reverse=True,
    )
    by_format = sorted(
        (
            {"format": r["store_store_format"], "net_sales": r["net_sales"]}
            for r in by_format
            if r["store_store_format"] not in (None, "Unknown", "Not Applicable")
        ),
        key=lambda r: r["net_sales"],
        reverse=True,
    )
    return {"by_country": by_country, "by_format": by_format}


@app.get("/api/channel")
def channel() -> dict:
    rows = _resolve(
        "net_sales",
        dimensions=["sales_channel.channel_name"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    by_channel = sorted(
        (
            {"channel": r["sales_channel_channel_name"], "net_sales": r["net_sales"]}
            for r in rows
            if r["net_sales"]
        ),
        key=lambda r: r["net_sales"],
        reverse=True,
    )
    return {"by_channel": by_channel}


@app.get("/api/promotions")
def promotions() -> dict:
    gross_sales = _scalar("gross_sales", period_start=HISTORY_START, period_end=HISTORY_END)
    discount = _scalar("discount", period_start=HISTORY_START, period_end=HISTORY_END)
    net_sales = _scalar("net_sales", period_start=HISTORY_START, period_end=HISTORY_END)
    promotional_share_pct = _scalar(
        "promotional_sales_share_pct", period_start=HISTORY_START, period_end=HISTORY_END
    )
    promotional_net_sales = (
        _scalar(
            "net_sales",
            filters={"promotion_key": -1},
            period_start=HISTORY_START,
            period_end=HISTORY_END,
        )
        or 0.0
    )
    base_net_sales = (
        _scalar(
            "net_sales",
            filters={"promotion_key": -2},
            period_start=HISTORY_START,
            period_end=HISTORY_END,
        )
        or 0.0
    )
    return {
        "gross_sales": gross_sales,
        "discount": discount,
        "net_sales": net_sales,
        "promotional_share_pct": promotional_share_pct,
        "promotional_net_sales": promotional_net_sales,
        "base_net_sales": base_net_sales,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
