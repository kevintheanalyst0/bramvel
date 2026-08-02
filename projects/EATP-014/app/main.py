"""EATP-014's Executive Dashboard Platform -- FastAPI + Apache ECharts.

Same architecture as EATP-008/009/010/011/012/013 (docs/adr/ADR-008,
ADR-015): every KPI the semantic layer already exposes calls
bramvel_platform.semantic.engine.resolver.resolve() directly, never a
reimplemented formula. This project defines zero new metrics and zero new
marts (charter: "Out of scope") -- it only recombines what EATP-008 (Sales),
EATP-009 (Inventory) and EATP-011 (Financial) already expose, one page per
committee concern.

Four things the resolver's single grouped-aggregate query cannot produce,
same precedent EATP-009/010/011/012/013 set (docs/architecture/platform.md:
"Consumers read core and mart_* only"): the P&L waterfall's fixed step
sequence, EBITDA/EBITDA Margin %/excess inventory value broken out by country
or department (computed.py's ebitda(), ebitda_margin_pct() and
excess_inventory_value() ignore request.dimensions entirely, by design --
each is a period-level figure, not one the catalog defines per country or
department), and the department-group ("business unit") P&L rollup. For
those, this app reads mart_finance / mart_inventory / core directly.

Known, permanent measurement-grain limitation (not fixed here, not
invented around): EATP-009's own validation (projects/EATP-009/README.md,
"Stockout rate lands within 0.3 points of the 3.1% generator parameter")
established that Stockout Rate %, Inventory Turnover and Days of Inventory
are measured from fact_inventory_snapshot's weekly, activity-scoped grain --
permanently different from the daily/full-assortment figures narrated in
docs/business/parameters.md, not a gap that will close. This dashboard
surfaces the three metrics (the semantic layer still governs them, they are
still meaningful period-over-period) with an explicit note, and excludes
them from the alert banner's threshold comparisons for the same reason: a
banner reading "Stockout Rate 26.9% breaches the 3.1% target" would
misrepresent a known grain difference as a business incident.

Alert thresholds compare only ratios verified to be scale-invariant and
genuinely comparable to the FY2025 figures in docs/business/parameters.md
(Gross Margin %, EBITDA Margin %, Shrinkage %) plus sign checks (negative
growth, negative EBITDA) that need no external benchmark at all. See
`_evaluate_alerts` -- a pure function, unit-tested with synthetic inputs
because the real FY2025 dev-scale figures currently trigger none of them
(a legitimate, checked state, not an untested code path).
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-014
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

# docs/business/parameters.md: history is 2021-01-01..2025-12-31, "current
# date for analysis" is 2025-12-31. FY2025 is both the latest full year and
# this dataset's "today".
HISTORY_START = "2021-01-01"
HISTORY_END = "2025-12-31"
CURRENT_FY_START = "2025-01-01"
CURRENT_FY_END = "2025-12-31"
CURRENT_FY = 2025

DEPARTMENT_GROUPS = ["corporate", "distribution_centre", "regional_warehouse", "store_operations"]
COUNTRIES = ["ES", "PT", "FR", "MX", "CO", "CL"]  # docs/business/parameters.md, Geography table

# Documented FY2025 company-narrative figures (docs/business/parameters.md,
# "Commercial performance (FY2025)" and "Operations") -- ratios only. These
# are scale-invariant, so they are valid alert benchmarks regardless of the
# `dev` profile's absolute-euro scale factor; absolute figures (Net Sales in
# EUR) are never compared to the narrative this way. Stockout Rate % /
# Inventory Turnover / Days of Inventory are deliberately excluded: see the
# module docstring's grain-limitation note.
BENCHMARKS = {
    "gross_margin_pct": 0.248,
    "ebitda_margin_pct": 0.069,
    "shrinkage_pct": 0.016,
}

# Sibling dashboards this project drills through to (README "How to run" in
# each project fixes these ports).
DOMAIN_APPS = {
    "sales": "http://localhost:8008",
    "inventory": "http://localhost:8009",
    "finance": "http://localhost:8011",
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
    title="Bramvel Executive Dashboard Platform",
    description="EATP-014 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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


def _blended_like_for_like() -> tuple[float | None, int]:
    """like_for_like_sales_pct resolves per eligible store (docs/model.md:
    the semantic layer's computed metric returns one row per store, not a
    single blended figure) -- same averaging EATP-008's executive-summary
    uses, reused here so this dashboard's headline number matches EATP-008's
    exactly (acceptance criterion: "Every number matches its domain report
    exactly").
    """
    rows = _resolve(
        "like_for_like_sales_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
    )
    values = [
        r["like_for_like_sales_pct"] for r in rows if r["like_for_like_sales_pct"] is not None
    ]
    return (sum(values) / len(values) if values else None), len(rows)


def _evaluate_alerts(inputs: dict) -> list[dict]:
    """Pure function: KPI values in, alert list out. Kept separate from the
    endpoints so it can be unit-tested against synthetic inputs (the real
    FY2025 `dev`-scale figures currently breach none of these -- see module
    docstring).

    Tolerances (materiality bands, not raw threshold crossings, to keep the
    banner quiet except for a genuine deviation -- design-system.md: this is
    "the cleanest screen in the platform"):
    - Margins: 1pp (gross), 0.5pp (EBITDA) below the documented FY2025 figure.
    - Shrinkage: 0.1pp above the documented FY2025 figure.
    - Growth / like-for-like / EBITDA: any negative value, no tolerance --
      a negative sign needs no external benchmark to be worth flagging.
    """
    alerts = []

    gm = inputs.get("gross_margin_pct")
    if gm is not None and gm < BENCHMARKS["gross_margin_pct"] - 0.01:
        alerts.append(
            {
                "severity": "warning",
                "metric": "gross_margin_pct",
                "message": (
                    f"Gross Margin % ({gm * 100:.1f}%) is more than 1pp below the "
                    "FY2025 target of 24.8% (docs/business/parameters.md)."
                ),
            }
        )

    em = inputs.get("ebitda_margin_pct")
    if em is not None and em < BENCHMARKS["ebitda_margin_pct"] - 0.005:
        alerts.append(
            {
                "severity": "warning",
                "metric": "ebitda_margin_pct",
                "message": (
                    f"EBITDA Margin % ({em * 100:.1f}%) is more than 0.5pp below the "
                    "FY2025 target of 6.9% (docs/business/parameters.md)."
                ),
            }
        )

    shrink = inputs.get("shrinkage_pct")
    if shrink is not None and shrink > BENCHMARKS["shrinkage_pct"] + 0.001:
        alerts.append(
            {
                "severity": "negative",
                "metric": "shrinkage_pct",
                "message": (
                    f"Shrinkage % ({shrink * 100:.2f}%) exceeds the FY2025 target of "
                    "1.6% (docs/business/parameters.md)."
                ),
            }
        )

    growth = inputs.get("sales_growth_pct")
    if growth is not None and growth < 0:
        alerts.append(
            {
                "severity": "negative",
                "metric": "sales_growth_pct",
                "message": f"Sales Growth % is negative ({growth * 100:.1f}%) versus the same period last year.",
            }
        )

    lfl = inputs.get("like_for_like_sales_pct")
    if lfl is not None and lfl < 0:
        alerts.append(
            {
                "severity": "negative",
                "metric": "like_for_like_sales_pct",
                "message": f"Like-for-Like Sales % is negative ({lfl * 100:.1f}%).",
            }
        )

    ebitda_v = inputs.get("ebitda")
    if ebitda_v is not None and ebitda_v < 0:
        alerts.append(
            {
                "severity": "negative",
                "metric": "ebitda",
                "message": "EBITDA is negative for FY2025.",
            }
        )

    return alerts


BY_COUNTRY_INVENTORY_NOTE = (
    "Inventory Turnover and Stockout Rate % in the country table below are computed at "
    "store locations only: breaking either metric down by store.country_code structurally "
    "excludes warehouse-held stock (dim_warehouse's own country_code is never reached "
    "through this dimension) from both the numerator and denominator. Verified against the "
    "built dev warehouse: warehouse-only snapshot rows are 56% of all inventory snapshot "
    "rows company-wide and carry a 47.3% stockout rate versus 1.0% at stores, and hold the "
    "large majority of on-hand value -- so this is a different, narrower measurement than "
    "the company-wide figures on the Executive Summary and CSCO pages, not a smaller sample "
    "of the same one. Shown here because store-network health is still a legitimate "
    "cross-country comparison in its own right; do not compare these two columns directly "
    "against this dashboard's company-wide Inventory Turnover / Stockout Rate % elsewhere."
)

INVENTORY_GRAIN_NOTE = (
    "Stockout Rate %, Inventory Turnover and Days of Inventory are measured from the "
    "weekly, activity-scoped inventory snapshot -- a permanently different grain from the "
    "daily/full-assortment figures narrated in docs/business/parameters.md, not a gap that "
    "narrows over time (projects/EATP-009/README.md). Shown here for period-over-period "
    "trend; excluded from this page's alert thresholds for the same reason."
)


@app.get("/api/executive-summary")
def executive_summary() -> dict:
    kpis = {
        "net_sales": _scalar("net_sales", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "sales_growth_pct": _scalar(
            "sales_growth_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "gross_margin_pct": _scalar(
            "gross_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "ebitda": _scalar("ebitda", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "ebitda_margin_pct": _scalar(
            "ebitda_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "operating_expenses": _scalar(
            "operating_expenses", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "transactions": _scalar(
            "transactions", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "average_ticket": _scalar(
            "average_ticket", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "inventory_turnover": _scalar(
            "inventory_turnover", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "days_of_inventory": _scalar(
            "days_of_inventory", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "stockout_rate_pct": _scalar(
            "stockout_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }
    lfl, lfl_stores = _blended_like_for_like()
    kpis["like_for_like_sales_pct"] = lfl

    alert_inputs = dict(kpis)
    alert_inputs["shrinkage_pct"] = _scalar(
        "shrinkage_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
    )
    alerts = _evaluate_alerts(alert_inputs)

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
        "current_year": CURRENT_FY,
        "kpis": kpis,
        "like_for_like_eligible_stores": lfl_stores,
        "alerts": alerts,
        "inventory_grain_note": INVENTORY_GRAIN_NOTE,
        "monthly_trend": monthly_trend,
    }


@app.get("/api/ceo")
def ceo_view() -> dict:
    kpis = {
        "net_sales": _scalar("net_sales", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "sales_growth_pct": _scalar(
            "sales_growth_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "gross_margin_pct": _scalar(
            "gross_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "ebitda_margin_pct": _scalar(
            "ebitda_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "inventory_turnover": _scalar(
            "inventory_turnover", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    annual_rows = _resolve(
        "net_sales", dimensions=["date.year"], period_start=HISTORY_START, period_end=HISTORY_END
    )
    annual_trend = sorted(
        ({"year": int(r["date_year"]), "net_sales": r["net_sales"]} for r in annual_rows),
        key=lambda r: r["year"],
    )

    country_rows = _resolve(
        "net_sales",
        dimensions=["store.country_code"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    by_country = sorted(
        (
            {"country": r["store_country_code"], "net_sales": r["net_sales"]}
            for r in country_rows
            if r["store_country_code"] is not None
        ),
        key=lambda r: r["net_sales"],
        reverse=True,
    )

    return {
        "profile": "dev (scale factor 0.001)",
        "kpis": kpis,
        "annual_trend": annual_trend,
        "by_country": by_country,
        "drill_through": [
            {"label": "View full Sales Intelligence report", "app": "sales", "tab": "store"},
            {
                "label": "View full Financial Intelligence report",
                "app": "finance",
                "tab": "country",
            },
        ],
    }


@app.get("/api/cfo")
def cfo_view() -> dict:
    kpis = {
        "revenue": _scalar("revenue", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "ebitda": _scalar("ebitda", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "ebitda_margin_pct": _scalar(
            "ebitda_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "operating_expenses": _scalar(
            "operating_expenses", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "days_payable_outstanding": _scalar(
            "days_payable_outstanding", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    totals = _mart(f"""
        SELECT
            SUM(revenue_eur) AS revenue, SUM(cogs_eur) AS cogs,
            SUM(gross_profit_eur) AS gross_profit, SUM(opex_eur) AS opex,
            SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = {CURRENT_FY}
    """)[0]
    waterfall = [
        {"name": "Revenue", "value": round(totals["revenue"], 2), "type": "total"},
        {"name": "COGS", "value": round(totals["cogs"], 2), "type": "decrease"},
        {"name": "Gross Profit", "value": round(totals["gross_profit"], 2), "type": "subtotal"},
        {"name": "Operating Expenses", "value": round(totals["opex"], 2), "type": "decrease"},
        {"name": "EBITDA", "value": round(totals["ebitda"], 2), "type": "total"},
    ]

    monthly_rows = _mart("""
        SELECT year, month, SUM(revenue_eur) AS revenue, SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        GROUP BY 1, 2
        ORDER BY 1, 2
    """)
    monthly_trend = [
        {
            "year": r["year"],
            "month": r["month"],
            "revenue": r["revenue"],
            "ebitda": r["ebitda"],
            "ebitda_margin_pct": (r["ebitda"] / r["revenue"]) if r["revenue"] else None,
        }
        for r in monthly_rows
    ]

    return {
        "profile": "dev (scale factor 0.001)",
        "kpis": kpis,
        "waterfall": waterfall,
        "monthly_trend": monthly_trend,
        "drill_through": [
            {"label": "View full Financial Intelligence report", "app": "finance", "tab": "pnl"},
        ],
    }


@app.get("/api/cco")
def cco_view() -> dict:
    kpis = {
        "net_sales": _scalar("net_sales", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "sales_growth_pct": _scalar(
            "sales_growth_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "average_ticket": _scalar(
            "average_ticket", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "units_sold": _scalar(
            "units_sold", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }
    lfl, lfl_stores = _blended_like_for_like()
    kpis["like_for_like_sales_pct"] = lfl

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

    country_rows = _resolve(
        "net_sales",
        dimensions=["store.country_code"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    by_country = sorted(
        (
            {"country": r["store_country_code"], "net_sales": r["net_sales"]}
            for r in country_rows
            if r["store_country_code"] is not None
        ),
        key=lambda r: r["net_sales"],
        reverse=True,
    )

    return {
        "profile": "dev (scale factor 0.001)",
        "current_year": CURRENT_FY,
        "kpis": kpis,
        "like_for_like_eligible_stores": lfl_stores,
        "monthly_trend": monthly_trend,
        "by_country": by_country,
        "drill_through": [
            {"label": "View full Sales Intelligence report", "app": "sales", "tab": "store"},
        ],
    }


@app.get("/api/coo")
def coo_view() -> dict:
    kpis = {
        "gross_margin_pct": _scalar(
            "gross_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "ebitda_margin_pct": _scalar(
            "ebitda_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "sell_through_pct": _scalar(
            "sell_through_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "operating_expenses": _scalar(
            "operating_expenses", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }
    lfl, lfl_stores = _blended_like_for_like()
    kpis["like_for_like_sales_pct"] = lfl

    monthly_rows = _mart(f"""
        SELECT year, month, SUM(revenue_eur) AS revenue, SUM(cogs_eur) AS cogs, SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = {CURRENT_FY}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """)
    margin_trend = [
        {
            "month": r["month"],
            "gross_margin_pct": ((r["revenue"] - r["cogs"]) / r["revenue"])
            if r["revenue"]
            else None,
            "ebitda_margin_pct": (r["ebitda"] / r["revenue"]) if r["revenue"] else None,
        }
        for r in monthly_rows
    ]

    # department_key = -2 ("Not Applicable") is the e-commerce/unattributed
    # revenue bucket the mart itself documents (finance_pnl_by_department_month.sql)
    # -- not a real department group, excluded here the same way EATP-011's
    # own top_departments list excludes it.
    opex_by_group = _mart(f"""
        SELECT department_group, SUM(opex_eur) AS opex, SUM(revenue_eur) AS revenue
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = {CURRENT_FY} AND department_key > 0
        GROUP BY 1
        ORDER BY opex DESC
    """)

    return {
        "profile": "dev (scale factor 0.001)",
        "kpis": kpis,
        "like_for_like_eligible_stores": lfl_stores,
        "margin_trend": margin_trend,
        "opex_by_department_group": opex_by_group,
        "drill_through": [
            {"label": "View full Financial Intelligence report", "app": "finance", "tab": "budget"},
        ],
    }


@app.get("/api/csco")
def csco_view() -> dict:
    kpis = {
        "inventory_turnover": _scalar(
            "inventory_turnover", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "days_of_inventory": _scalar(
            "days_of_inventory", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "stockout_rate_pct": _scalar(
            "stockout_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "in_stock_rate_pct": _scalar(
            "in_stock_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        # excess_inventory_value is an "as of" figure (semi-additive base
        # fact under it), same period convention as EATP-009's own KPI.
        "excess_inventory_value": _scalar(
            "excess_inventory_value", period_start=HISTORY_END, period_end=HISTORY_END
        ),
    }

    monthly_rows = _resolve(
        "stockout_rate_pct",
        dimensions=["date.year", "date.month"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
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

    excess_by_country = _mart("""
        SELECT
            COALESCE(s.country_code, w.country_code) AS country_code,
            SUM(m.on_hand_value_eur) FILTER (WHERE m.is_excess) AS excess_value_eur
        FROM mart_inventory.inventory_weekly_position_by_sku_location AS m
        LEFT JOIN core.dim_store AS s ON m.store_key = s.store_key
        LEFT JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        WHERE m.date_key = (SELECT MAX(date_key) FROM mart_inventory.inventory_weekly_position_by_sku_location)
            AND COALESCE(s.country_code, w.country_code) IS NOT NULL
        GROUP BY 1
        ORDER BY excess_value_eur DESC
    """)

    return {
        "profile": "dev (scale factor 0.001)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "inventory_grain_note": INVENTORY_GRAIN_NOTE,
        "monthly_trend": monthly_trend,
        "excess_by_country": excess_by_country,
        "drill_through": [
            {
                "label": "View full Inventory Intelligence report",
                "app": "inventory",
                "tab": "excess",
            },
        ],
    }


@app.get("/api/comparison")
def comparison() -> dict:
    sales_rows = _resolve(
        "net_sales",
        dimensions=["store.country_code"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    margin_rows = _resolve(
        "gross_margin_pct",
        dimensions=["store.country_code"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    turnover_rows = _resolve(
        "inventory_turnover",
        dimensions=["store.country_code"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    stockout_rows = _resolve(
        "stockout_rate_pct",
        dimensions=["store.country_code"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    # EBITDA / EBITDA Margin % by country: computed.py's ebitda() ignores
    # request.dimensions entirely (period-level metric, not one the catalog
    # defines per country) -- read mart_finance directly instead, same
    # precedent as EATP-011's own /api/country-comparison.
    finance_rows = _mart(f"""
        SELECT
            d.country_code,
            SUM(m.revenue_eur) AS revenue,
            SUM(m.ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month AS m
        INNER JOIN core.dim_department AS d ON m.department_key = d.department_key
        WHERE m.year = {CURRENT_FY} AND d.country_code IS NOT NULL
        GROUP BY 1
    """)

    net_sales_by_country = {
        r["store_country_code"]: r["net_sales"] for r in sales_rows if r["store_country_code"]
    }
    margin_by_country = {
        r["store_country_code"]: r["gross_margin_pct"]
        for r in margin_rows
        if r["store_country_code"]
    }
    turnover_by_country = {
        r["store_country_code"]: r["inventory_turnover"]
        for r in turnover_rows
        if r["store_country_code"]
    }
    stockout_by_country = {
        r["store_country_code"]: r["stockout_rate_pct"]
        for r in stockout_rows
        if r["store_country_code"]
    }
    finance_by_country = {r["country_code"]: r for r in finance_rows}

    by_country = []
    for code in COUNTRIES:
        fin = finance_by_country.get(code, {})
        fin_revenue = fin.get("revenue")
        fin_ebitda = fin.get("ebitda")
        by_country.append(
            {
                "country": code,
                "net_sales": net_sales_by_country.get(code),
                "gross_margin_pct": margin_by_country.get(code),
                "ebitda_margin_pct": (fin_ebitda / fin_revenue) if fin_revenue else None,
                "inventory_turnover": turnover_by_country.get(code),
                "stockout_rate_pct": stockout_by_country.get(code),
            }
        )
    by_country.sort(key=lambda r: r["net_sales"] or 0, reverse=True)

    # Same -2 "Not Applicable" exclusion as coo_view's opex_by_department_group.
    by_business_unit = _mart(f"""
        SELECT department_group, SUM(revenue_eur) AS revenue, SUM(opex_eur) AS opex, SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = {CURRENT_FY} AND department_key > 0
        GROUP BY 1
        ORDER BY revenue DESC
    """)

    return {
        "profile": "dev (scale factor 0.001)",
        "inventory_grain_note": INVENTORY_GRAIN_NOTE,
        "by_country_inventory_note": BY_COUNTRY_INVENTORY_NOTE,
        "business_unit_note": (
            "'Business unit' has no column anywhere in the warehouse (no source system emits "
            "it, docs/catalogs/conformed-dimensions.md has no such attribute). department_group "
            "(Corporate / Distribution Centre / Regional Warehouse / Store Operations) is the "
            "nearest thing that actually exists at the fact grain, and is used here as the "
            "operative business-unit segmentation -- the same EATP-011 design decision "
            "(bramvel_platform/transform/models/marts/finance/finance_pnl_by_department_month.sql)."
        ),
        "by_country": by_country,
        "by_business_unit": by_business_unit,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
