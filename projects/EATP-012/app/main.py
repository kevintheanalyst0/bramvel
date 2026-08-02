"""EATP-012's Customer Intelligence dashboard -- FastAPI + Apache ECharts.

Same architecture as EATP-008/009/010/011 (docs/adr/ADR-008, ADR-015): every
KPI the semantic layer already exposes calls
bramvel_platform.semantic.engine.resolver.resolve() directly, never a
reimplemented formula. Building this project's Retention/Churn/Recency tabs
surfaced two real bugs in the shared semantic engine's customer domain
(bramvel_platform/semantic/engine/computed.py) -- fixed there, not routed
around here; see that file's docstrings and this project's README.

Three things the resolver's single grouped-aggregate query cannot produce:
cohort retention (a registration-month x tenure-month grid), the CLV
per-customer model (projects/EATP-012/src/clv), and channel migration. For
those, this app reads mart_customer and core directly, per
docs/architecture/platform.md ("Consumers read core and mart_* only") --
the same precedent EATP-009/010/011 set.
"""

from __future__ import annotations

import importlib.util
import sys
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-012
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
SRC = PROJECT_DIR / "src"

sys.path.insert(0, str(REPO_ROOT))


def _load_package(unique_name: str, package_dir: Path):
    if unique_name in sys.modules:
        return sys.modules[unique_name]
    spec = importlib.util.spec_from_file_location(
        unique_name,
        package_dir / "__init__.py",
        submodule_search_locations=[str(package_dir)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


_load_package("eatp012_clv", SRC / "clv")

from eatp012_clv import model as clv_model  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

# docs/business/parameters.md: history is 2021-01-01..2025-12-31, "current
# date for analysis" is 2025-12-31.
HISTORY_START = "2021-01-01"
HISTORY_END = "2025-12-31"
CURRENT_FY_START = "2025-01-01"
CURRENT_FY_END = "2025-12-31"
STORE_FORMATS = ["hyper", "market", "express"]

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
    title="Bramvel Customer Intelligence",
    description="EATP-012 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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


def _month_ends(n_months: int, last: str = HISTORY_END) -> list[str]:
    """The last calendar day of each of the trailing n_months months, most
    recent last -- e.g. n_months=3, last=2025-12-31 -> [2025-10-31,
    2025-11-30, 2025-12-31]. Used to build monthly trends by calling the
    governed resolver once per point, the same "loop the semantic layer"
    pattern EATP-011 used for its P&L monthly trend.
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
        result.append(str(date(next_y, next_m, 1) - date.resolution))
    return result


def _month_start(month_end: str) -> str:
    d = date.fromisoformat(month_end)
    return str(date(d.year, d.month, 1))


@app.get("/api/base-health")
def base_health() -> dict:
    kpis = {
        "active_customers": _scalar("active_customers", period_end=CURRENT_FY_END),
        "identification_rate_pct": _scalar(
            "identification_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "purchase_frequency": _scalar("purchase_frequency", period_end=CURRENT_FY_END),
        "average_customer_value": _scalar("average_customer_value", period_end=CURRENT_FY_END),
    }
    recency_rows = _mart(
        "SELECT recency_days FROM mart_customer.customer_rfm WHERE recency_days IS NOT NULL"
    )
    recency_sorted = sorted(r["recency_days"] for r in recency_rows)
    kpis["median_recency_days"] = (
        recency_sorted[len(recency_sorted) // 2] if recency_sorted else None
    )

    by_format_raw = _resolve(
        "identification_rate_pct",
        dimensions=["store.store_format"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    by_format = {r["store_store_format"]: r["identification_rate_pct"] for r in by_format_raw}
    identification_by_format = [
        {"store_format": fmt, "identification_rate_pct": by_format.get(fmt)}
        for fmt in STORE_FORMATS
    ]
    ecommerce_identification_rate_pct = by_format.get("Not Applicable")

    trend = []
    for month_end in _month_ends(24):
        trend.append(
            {
                "month_end": month_end,
                "active_customers": _scalar("active_customers", period_end=month_end),
            }
        )

    return {
        "profile": "dev (scale factor 0.001)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "identification_by_format": identification_by_format,
        "ecommerce_identification_rate_pct": ecommerce_identification_rate_pct,
        "coverage_note": {
            "parameter_pct": 0.62,
            "measured_pct": kpis["identification_rate_pct"],
        },
        "active_customers_trend": trend,
    }


@app.get("/api/retention")
def retention() -> dict:
    kpis = {
        "retention_rate_pct": _scalar(
            "retention_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "churn_rate_pct": _scalar(
            "churn_rate_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    # Quarterly roll-up of the month-grain mart, purely for a readable
    # heatmap axis (20 quarters instead of 60 registration months) -- the
    # underlying cohort is still computed on registration month, per the
    # charter's acceptance criterion; see customer_cohort_retention.sql.
    cohort_rows = _mart("""
        SELECT
            date_trunc('quarter', registration_month) AS registration_quarter,
            months_since_registration,
            SUM(cohort_size) AS cohort_size,
            SUM(active_customers) AS active_customers,
            SUM(active_customers)::DOUBLE / NULLIF(SUM(cohort_size), 0) AS retention_pct
        FROM mart_customer.customer_cohort_retention
        WHERE months_since_registration <= 24
        GROUP BY 1, 2
        ORDER BY 1, 2
    """)

    monthly_trend = []
    for month_end in _month_ends(24):
        month_start = _month_start(month_end)
        monthly_trend.append(
            {
                "month_end": month_end,
                "retention_rate_pct": _scalar(
                    "retention_rate_pct", period_start=month_start, period_end=month_end
                ),
            }
        )

    return {
        "kpis": kpis,
        "cohort_min_registration_month": HISTORY_START,
        "cohort_scope_note": (
            "Cohorts registered from 2021-01 onward only -- transaction history "
            "starts 2021-01-01, so earlier registrants' month-zero behaviour "
            "isn't observable in this warehouse."
        ),
        "cohort_cells": cohort_rows,
        "monthly_retention_trend": monthly_trend,
    }


@app.get("/api/value")
def value() -> dict:
    rows, assumptions = clv_model.compute_customer_clv(_state["con"].cursor(), _state["registry"])
    active = sorted(r["clv_eur"] for r in rows if r["clv_eur"] > 0)
    total_clv = sum(active)
    kpis = {
        "total_clv_eur": total_clv,
        "average_clv_eur": (total_clv / len(active)) if active else None,
        "median_clv_eur": active[len(active) // 2] if active else None,
        "active_customer_count": len(active),
        "expected_lifespan_years": assumptions.expected_lifespan_years,
        "churn_rate_pct_used": assumptions.churn_rate_pct,
    }

    top_customers = sorted(rows, key=lambda r: -r["clv_eur"])[:15]

    return {
        "kpis": kpis,
        "assumptions": asdict(assumptions),
        "tiers": clv_model.clv_tiers(rows),
        "top_customers": [
            {
                "customer_id": r["customer_id"],
                "loyalty_tier": r["loyalty_tier"],
                "country_code": r["country_code"],
                "clv_eur": round(r["clv_eur"], 2),
                "net_sales_12mo_eur": round(r["net_sales_12mo_eur"], 2),
                "margin_source": r["margin_source"],
            }
            for r in top_customers
        ],
    }


@app.get("/api/channel")
def channel() -> dict:
    rows = _mart("""
        SELECT registration_channel, current_channel, customer_count, net_sales_12mo_eur
        FROM mart_customer.customer_channel_migration
        ORDER BY customer_count DESC
    """)

    reg_labels = {"app": "Registered: App", "store": "Registered: Store", "web": "Registered: Web"}
    cur_labels = {c: f"Now: {c}" for c in {r["current_channel"] for r in rows}}

    nodes = [{"name": n} for n in list(dict.fromkeys(reg_labels.values()))] + [
        {"name": n} for n in list(dict.fromkeys(cur_labels.values()))
    ]
    links = [
        {
            "source": reg_labels.get(r["registration_channel"], r["registration_channel"]),
            "target": cur_labels[r["current_channel"]],
            "value": r["customer_count"],
        }
        for r in rows
    ]

    return {
        "sankey": {"nodes": nodes, "links": links},
        "raw": rows,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
