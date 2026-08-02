"""EATP-013's Human Resources Intelligence dashboard -- FastAPI + Apache
ECharts. Same architecture as EATP-008/009/010/011/012 (docs/adr/ADR-008,
ADR-015): every KPI the semantic layer already exposes calls
bramvel_platform.semantic.engine.resolver.resolve() directly, never a
reimplemented formula.

bramvel_platform/semantic/registry/hr.yaml marks three catalog metrics
`status: blocked` -- full_time_equivalent, voluntary_turnover_pct,
absenteeism_rate_pct -- because the HRIS source has no fte_ratio column, no
separation-reason field, and no absence data at all. This dashboard does not
compute them (docs/catalogs/kpi-catalog.md hard rule: never invent a
business figure). Sales per FTE is consequently blocked too (it depends on
FTE) and is surfaced in the Tenure & Productivity tab as an explicit
"not available" note with its reason, per the charter's acceptance
criterion ("Sales per FTE ... says so").

Three things the resolver's single grouped-aggregate query cannot produce:
tenure distribution (a bucketed histogram), hire-cohort survival (a
hire-month x months-since-hire grid), and the store-operations-scoped
Labour Cost Ratio % (the registry's labour_cost_ratio_pct is company-wide --
all departments vs. all sales including e-commerce; the charter scopes this
narrower). For those, this app reads mart_hr / core directly, per
docs/architecture/platform.md ("Consumers read core and mart_* only") -- the
same precedent EATP-009/010/011/012 set. Turnover's seasonal-contract-end
vs. other-leaver breakdown is mart-only for the same reason: computed.py's
turnover_rate_pct ignores request.dimensions entirely.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-013
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

# docs/business/parameters.md: history is 2021-01-01..2025-12-31, "current
# date for analysis" is 2025-12-31.
HISTORY_END = "2025-12-31"
CURRENT_FY_START = "2025-01-01"
CURRENT_FY_END = "2025-12-31"
DEPARTMENT_GROUPS = ["corporate", "distribution_centre", "regional_warehouse", "store_operations"]
TENURE_BUCKET_ORDER = ["< 1 year", "1-2 years", "2-3 years", "3-5 years", "5+ years"]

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
    title="Bramvel Human Resources Intelligence",
    description="EATP-013 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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
    # several requests concurrently (EATP-008's docs/model.md concurrency bug).
    return resolve(_state["con"].cursor(), request, _state["registry"])


def _scalar(metric: str, **kwargs) -> float | None:
    rows = _resolve(metric, **kwargs)
    return rows[0][metric] if rows else None


def _mart(sql: str) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql)
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def _month_bounds(n_months: int, last: str = HISTORY_END) -> list[tuple[str, str]]:
    """(month_start, month_end) pairs for the trailing n_months months,
    most recent last -- same pattern as EATP-012's _month_ends, extended to
    return both bounds since turnover_rate_pct needs a period, not a point.
    """
    end = date.fromisoformat(last)
    months = []
    y, m = end.year, end.month
    for _ in range(n_months):
        months.append((y, m))
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    months.reverse()
    result = []
    for y, m in months:
        next_m, next_y = (1, y + 1) if m == 12 else (m + 1, y)
        month_end = str(date(next_y, next_m, 1) - date.resolution)
        month_start = str(date(y, m, 1))
        result.append((month_start, month_end))
    return result


@app.get("/api/headcount-cost")
def headcount_cost() -> dict:
    headcount = _scalar("headcount", period_end=CURRENT_FY_END)
    avg_tenure = _scalar("average_tenure", period_end=CURRENT_FY_END)

    dec_2025_cost = _mart("""
        SELECT SUM(total_labour_cost_eur) AS cost, SUM(seasonal_headcount) AS seasonal
        FROM mart_hr.hr_workforce_by_department_month
        WHERE year = 2025 AND month = 12
    """)[0]
    department_count = _mart("""
        SELECT COUNT(DISTINCT department_key) AS n
        FROM mart_hr.hr_workforce_by_department_month
        WHERE year = 2025 AND month = 12
    """)[0]["n"]

    kpis = {
        "headcount": headcount,
        "total_labour_cost_eur": dec_2025_cost["cost"],
        "seasonal_headcount": dec_2025_cost["seasonal"],
        "department_count": department_count,
        "average_tenure_years": avg_tenure,
    }

    # Employment-type trend, FY2025 -- makes seasonal December inflation
    # visible (acceptance criterion). Read from the mart, NOT resolve() with
    # dimensions=["employee.employment_type"]: the resolver's semi-additive
    # "latest snapshot" window picks each GROUP's own latest date_key
    # independently (bramvel_platform/semantic/engine/builder.py
    # _fact_ctes_for_terms, PARTITION BY group_cols). That is correct for an
    # identity dimension where a stale entity should still show its last
    # known state (e.g. a store's last-reported inventory), but wrong here:
    # employment_type = 'seasonal' has a genuine, expected gap (no seasonal
    # employees exist Feb-Oct), so every period_end in that gap silently
    # resolves to the stale pre-gap month instead of 0 -- verified against
    # the built `dev` warehouse: resolve("headcount",
    # dimensions=["employee.employment_type"], period_end="2025-01-31")
    # returned seasonal=1738 (December 2024's count) instead of the true 0.
    # hr_workforce_by_department_month.sql has no such issue -- it is a
    # plain GROUP BY per calendar month, not a latest-per-group window.
    trend_rows = _mart("""
        SELECT year, month, month_start,
            SUM(full_time_headcount) AS full_time,
            SUM(part_time_headcount) AS part_time,
            SUM(seasonal_headcount) AS seasonal
        FROM mart_hr.hr_workforce_by_department_month
        WHERE year = 2025
        GROUP BY 1, 2, 3
        ORDER BY 1, 2
    """)
    trend = [
        {
            "month_end": str(r["month_start"]),
            "full_time": r["full_time"],
            "part_time": r["part_time"],
            "seasonal": r["seasonal"],
        }
        for r in trend_rows
    ]

    by_group_rows = _resolve(
        "headcount", dimensions=["department.department_group"], period_end=CURRENT_FY_END
    )
    by_group = {r["department_department_group"]: r["headcount"] for r in by_group_rows}
    headcount_by_group = [
        {"department_group": g, "headcount": by_group.get(g, 0)} for g in DEPARTMENT_GROUPS
    ]

    org_rows = _resolve(
        "headcount",
        dimensions=["department.department_group", "geography.country_code"],
        period_end=CURRENT_FY_END,
    )

    return {
        "profile": "dev (scale factor 0.001) -- headcount and labour cost are unscaled, real-world figures regardless of profile (docs/catalogs/conformed-dimensions.md)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "headcount_trend": trend,
        "seasonal_note": (
            "Store operations hires seasonal contracts every November and ends them every "
            "January -- December headcount is structurally inflated by this uplift, not organic "
            "growth (docs/domains/human-resources.md)."
        ),
        "headcount_by_group": headcount_by_group,
        "org_chart": [
            {
                "department_group": r["department_department_group"],
                "country_code": r["geography_country_code"],
                "headcount": r["headcount"],
            }
            for r in org_rows
            if r["headcount"]
        ],
    }


@app.get("/api/turnover")
def turnover() -> dict:
    rate_fy2025 = _scalar(
        "turnover_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
    )
    mart_totals = _mart("""
        SELECT
            SUM(leavers_count) AS leavers,
            SUM(seasonal_contract_end_leavers_count) AS seasonal_leavers,
            SUM(other_leavers_count) AS other_leavers
        FROM mart_hr.hr_turnover_by_department_month
        WHERE year = 2025
    """)[0]

    kpis = {
        "turnover_rate_pct_fy2025": rate_fy2025,
        "leavers_fy2025": mart_totals["leavers"],
        "seasonal_contract_end_leavers_fy2025": mart_totals["seasonal_leavers"],
        "other_leavers_fy2025": mart_totals["other_leavers"],
    }

    trend = []
    for month_start, month_end in _month_bounds(12):
        trend.append(
            {
                "month_end": month_end,
                "turnover_rate_pct_annualised": _scalar(
                    "turnover_rate_pct", period_start=month_start, period_end=month_end
                ),
            }
        )

    by_group = _mart("""
        SELECT
            department_group,
            SUM(leavers_count) AS leavers,
            AVG(average_headcount) AS avg_headcount_per_month,
            SUM(leavers_count) / NULLIF(SUM(average_headcount), 0) * 12 AS turnover_rate_pct_annualised
        FROM mart_hr.hr_turnover_by_department_month
        WHERE year = 2025
        GROUP BY 1
        ORDER BY 1
    """)

    leaver_mix = _mart("""
        SELECT month_start, seasonal_contract_end_leavers_count, other_leavers_count
        FROM (
            SELECT
                month_start,
                SUM(seasonal_contract_end_leavers_count) AS seasonal_contract_end_leavers_count,
                SUM(other_leavers_count) AS other_leavers_count
            FROM mart_hr.hr_turnover_by_department_month
            WHERE year = 2025
            GROUP BY 1
        )
        ORDER BY month_start
    """)

    return {
        "period_note": "Turnover Rate % is always annualised (docs/catalogs/kpi-catalog.md). KPI figure covers FY2025 (2025-01-01 to 2025-12-31).",
        "kpis": kpis,
        "monthly_trend": trend,
        "by_department_group": by_group,
        "leaver_mix_note": (
            "The source has no separation-reason field (bramvel_platform/semantic/registry/hr.yaml), "
            "so leavers cannot be split into voluntary/involuntary. What IS observable: whether the "
            "leaver's contract was employment_type = 'seasonal' (an expected, planned contract end) or not."
        ),
        "leaver_mix": leaver_mix,
    }


@app.get("/api/tenure-productivity")
def tenure_productivity() -> dict:
    avg_tenure = _scalar("average_tenure", period_end=CURRENT_FY_END)
    avg_tenure_by_group = _resolve(
        "average_tenure", dimensions=["department.department_group"], period_end=CURRENT_FY_END
    )

    labour_cost_ratio = _mart("""
        SELECT
            SUM(labour_cost_eur) / NULLIF(SUM(net_sales_eur_scale_corrected), 0) AS ratio
        FROM mart_hr.hr_labour_cost_vs_sales_store_ops
        WHERE year = 2025
    """)[0]["ratio"]

    distribution_rows = _mart("""
        SELECT department_group, tenure_bucket, SUM(employee_count) AS employee_count
        FROM mart_hr.hr_tenure_distribution_by_department
        GROUP BY 1, 2
    """)

    survival_rows = _mart("""
        SELECT
            CASE WHEN employment_type = 'seasonal' THEN 'Seasonal contracts' ELSE 'Full-time / part-time' END
                AS cohort_type,
            months_since_hire,
            SUM(cohort_size) AS cohort_size,
            SUM(active_employees) AS active_employees,
            SUM(active_employees)::DOUBLE / NULLIF(SUM(cohort_size), 0) AS survival_pct
        FROM mart_hr.hr_tenure_cohort_survival
        WHERE months_since_hire <= 12
        GROUP BY 1, 2
        ORDER BY 1, 2
    """)

    cost_ratio_trend = _mart("""
        SELECT country_code, month, labour_cost_ratio_pct
        FROM mart_hr.hr_labour_cost_vs_sales_store_ops
        WHERE year = 2025
        ORDER BY country_code, month
    """)

    return {
        "kpis": {
            "average_tenure_years": avg_tenure,
            "labour_cost_ratio_pct_store_ops_fy2025": labour_cost_ratio,
            "sales_per_fte": None,
        },
        "sales_per_fte_note": (
            "Not available: Sales per FTE requires Full-Time Equivalent, which is blocked -- "
            "fact_employee_snapshot has no fte_ratio column, only employment_type "
            "(full_time / part_time / seasonal), and converting that to a ratio would mean "
            "inventing a business figure not in docs/business/parameters.md "
            "(bramvel_platform/semantic/registry/hr.yaml)."
        ),
        "average_tenure_by_group": [
            {
                "department_group": r["department_department_group"],
                "average_tenure_years": r["average_tenure"],
            }
            for r in avg_tenure_by_group
        ],
        "tenure_distribution": distribution_rows,
        "tenure_bucket_order": TENURE_BUCKET_ORDER,
        "cohort_survival": survival_rows,
        "labour_cost_ratio_note": (
            "Store operations labour cost against store-channel net sales only (charter scope) -- "
            "narrower than the general Labour Cost Ratio %, which would be company-wide. Net sales "
            "at `dev` scale is corrected by the documented scale factor (1/0.001) to be comparable "
            "to labour cost, which is generated unscaled (hr_labour_cost_vs_sales_store_ops.sql)."
        ),
        "labour_cost_ratio_trend": cost_ratio_trend,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
