"""EATP-011's Financial Intelligence dashboard -- FastAPI + Apache ECharts.

Same architecture as EATP-008/009/010 (docs/adr/ADR-008, ADR-015): every KPI
the semantic layer already exposes calls bramvel_platform.semantic.engine.
resolver.resolve() directly, never a reimplemented formula.

Three views need something the resolver's single grouped-aggregate query
cannot produce -- EBITDA by department/country (computed.py's ebitda()/
ebitda_margin_pct() ignore requested dimensions entirely, by design: EBITDA
is a period metric, not one the catalog defines per department or country),
the payables aging breakdown, and the P&L waterfall's fixed step sequence.
For those, this app reads mart_finance and core directly, per
docs/architecture/platform.md ("Consumers read core and mart_* only") --
the same precedent EATP-009/010 set. Every such query is a plain read of
columns the mart/fact already carries; no formula is reimplemented here.

Budget vs. Actual and Cash Conversion Cycle are `blocked` in
semantic/registry/finance.yaml -- no budget source system exists anywhere
in EATP-000, and no receivables fact exists in the warehouse. Both are
surfaced with their blocked_reason rather than fabricated, same precedent
as EATP-010's Purchase Price Variance.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-011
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
    title="Bramvel Financial Intelligence",
    description="EATP-011 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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


def _blocked_reason(metric_name: str) -> str:
    return _state["registry"][metric_name].blocked_reason.strip()


@app.get("/api/pnl")
def pnl() -> dict:
    kpis = {
        "revenue": _scalar("revenue", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "gross_margin_pct": _scalar(
            "gross_margin_pct_finance", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "operating_expenses": _scalar(
            "operating_expenses", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "ebitda": _scalar("ebitda", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "ebitda_margin_pct": _scalar(
            "ebitda_margin_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    row = _mart("""
        SELECT
            SUM(revenue_eur) AS revenue,
            SUM(cogs_eur) AS cogs,
            SUM(gross_profit_eur) AS gross_profit,
            SUM(opex_eur) AS opex,
            SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = 2025
    """)[0]
    waterfall = [
        {"name": "Revenue", "value": round(row["revenue"], 2), "type": "total"},
        {"name": "COGS", "value": round(row["cogs"], 2), "type": "decrease"},
        {"name": "Gross Profit", "value": round(row["gross_profit"], 2), "type": "subtotal"},
        {"name": "Operating Expenses", "value": round(row["opex"], 2), "type": "decrease"},
        {"name": "EBITDA", "value": round(row["ebitda"], 2), "type": "total"},
    ]

    monthly_rows = _mart("""
        SELECT year, month, SUM(revenue_eur) AS revenue, SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        GROUP BY 1, 2
        ORDER BY 1, 2
    """)

    return {
        "profile": "dev (scale factor 0.001)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "waterfall": waterfall,
        "monthly_trend": monthly_rows,
    }


@app.get("/api/budget-vs-actual")
def budget_vs_actual() -> dict:
    by_group = _mart("""
        SELECT
            department_group,
            SUM(revenue_eur) AS revenue,
            SUM(opex_eur) AS opex,
            SUM(ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = 2025
        GROUP BY 1
        ORDER BY opex DESC
    """)

    top_departments = _mart("""
        SELECT department_name, department_group, SUM(opex_eur) AS opex, SUM(revenue_eur) AS revenue
        FROM mart_finance.finance_pnl_by_department_month
        WHERE year = 2025 AND department_key > 0
        GROUP BY 1, 2
        ORDER BY opex DESC
        LIMIT 15
    """)

    return {
        "budget_variance_blocked_reason": _blocked_reason("budget_variance"),
        "grain_note": "Actuals shown at department-month grain, rolled up here to department and department-group for FY2025. No budget line is presented at any finer grain, since none exists to present.",
        "by_department_group": by_group,
        "top_departments_by_opex": top_departments,
    }


@app.get("/api/payables")
def payables() -> dict:
    kpis = {
        "days_payable_outstanding": _scalar(
            "days_payable_outstanding", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "cash_conversion_cycle_blocked_reason": _blocked_reason("cash_conversion_cycle"),
    }

    totals = _mart("""
        SELECT
            SUM(open_invoice_amount_eur) - SUM(overdue_invoice_amount_eur) AS current_open,
            SUM(overdue_invoice_amount_eur) AS overdue,
            SUM(paid_invoice_amount_eur) AS paid
        FROM mart_finance.finance_ap_aging_by_supplier
    """)[0]
    aging_donut = [
        {"name": "Open, not yet due", "value": round(totals["current_open"], 2)},
        {"name": "Overdue", "value": round(totals["overdue"], 2)},
        {"name": "Paid", "value": round(totals["paid"], 2)},
    ]

    top_overdue = _mart("""
        SELECT supplier_name, country, overdue_invoice_count, overdue_invoice_amount_eur
        FROM mart_finance.finance_ap_aging_by_supplier
        WHERE overdue_invoice_amount_eur > 0
        ORDER BY overdue_invoice_amount_eur DESC
        LIMIT 15
    """)

    return {
        "kpis": kpis,
        "aging_donut": aging_donut,
        "top_overdue_suppliers": top_overdue,
    }


@app.get("/api/country-comparison")
def country_comparison() -> dict:
    # Only Store Operations departments carry a country_code (dim_department:
    # Corporate/DC/RW departments, and the -2 Not Applicable e-commerce
    # bucket, do not) -- this compares the 6 countries' physical retail
    # footprint, not the whole company. docs/domains/finance.md's own scope
    # excludes store-level overhead allocation; this is the same boundary
    # one level up.
    rows = _mart("""
        SELECT
            d.country_code,
            SUM(m.revenue_eur) AS revenue,
            SUM(m.gross_profit_eur) AS gross_profit,
            SUM(m.opex_eur) AS opex,
            SUM(m.ebitda_eur) AS ebitda
        FROM mart_finance.finance_pnl_by_department_month AS m
        INNER JOIN core.dim_department AS d ON m.department_key = d.department_key
        WHERE m.year = 2025 AND d.country_code IS NOT NULL
        GROUP BY 1
        ORDER BY revenue DESC
    """)
    for r in rows:
        r["gross_margin_pct"] = (r["gross_profit"] / r["revenue"]) if r["revenue"] else None
        r["ebitda_margin_pct"] = (r["ebitda"] / r["revenue"]) if r["revenue"] else None

    return {"by_country": rows}


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
