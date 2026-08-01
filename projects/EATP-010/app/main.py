"""EATP-010's Procurement Intelligence dashboard -- FastAPI + Apache ECharts.

Same architecture as EATP-008/EATP-009 (docs/adr/ADR-008, ADR-015): every KPI
and dimensional breakdown the semantic layer already exposes calls
bramvel_platform.semantic.engine.resolver.resolve() directly, never a
reimplemented formula.

Three views need something the resolver's single grouped-aggregate query
cannot produce -- a three-stage Supplier x Category x Warehouse-type
breakdown for the Sankey, the full 2,840-supplier scorecard (must include
suppliers with zero orders, which the resolver would silently omit since it
only ever aggregates rows present in a fact), and a lead-time histogram
bucketed by a derived expression. For those, this app reads `mart_procurement`
and `core` directly, per docs/architecture/platform.md ("Consumers read
core and mart_* only") -- the same precedent EATP-009 set. Every such query
is a plain read of columns the mart/fact already carries; no formula is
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
PROJECT_DIR = APP_DIR.parent  # projects/EATP-010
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
    title="Bramvel Procurement Intelligence",
    description="EATP-010 -- calls the semantic layer directly (ADR-008 / ADR-015).",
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


_TOP_SUPPLIERS_FOR_SANKEY = 12


@app.get("/api/spend-analysis")
def spend_analysis() -> dict:
    kpis = {
        "purchase_spend": _scalar(
            "purchase_spend", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "purchase_orders": _scalar(
            "purchase_orders", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "otif_pct": _scalar("otif_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "supplier_concentration_pct": _scalar(
            "supplier_concentration_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    top_suppliers = _mart(f"""
        SELECT m.supplier_key, s.supplier_name, SUM(m.received_amount_eur) AS spend
        FROM mart_procurement.procurement_spend_by_supplier_category_warehouse AS m
        INNER JOIN core.dim_supplier AS s ON m.supplier_key = s.supplier_key
        GROUP BY 1, 2
        ORDER BY spend DESC
        LIMIT {_TOP_SUPPLIERS_FOR_SANKEY}
    """)
    top_supplier_keys = {r["supplier_key"] for r in top_suppliers}
    top_supplier_name = {r["supplier_key"]: r["supplier_name"] for r in top_suppliers}

    flows = _mart("""
        SELECT
            m.supplier_key,
            m.category,
            w.warehouse_type,
            SUM(m.received_amount_eur) AS spend
        FROM mart_procurement.procurement_spend_by_supplier_category_warehouse AS m
        INNER JOIN core.dim_warehouse AS w ON m.warehouse_key = w.warehouse_key
        GROUP BY 1, 2, 3
        HAVING SUM(m.received_amount_eur) > 0
    """)

    supplier_to_category: dict[tuple[str, str], float] = {}
    category_to_warehouse: dict[tuple[str, str], float] = {}
    for row in flows:
        supplier_label = (
            top_supplier_name[row["supplier_key"]]
            if row["supplier_key"] in top_supplier_keys
            else "Other suppliers"
        )
        cat_key = (supplier_label, row["category"])
        supplier_to_category[cat_key] = supplier_to_category.get(cat_key, 0) + row["spend"]
        wh_label = (
            "Distribution Centre"
            if row["warehouse_type"] == "distribution_centre"
            else "Regional Warehouse"
        )
        wh_key = (row["category"], wh_label)
        category_to_warehouse[wh_key] = category_to_warehouse.get(wh_key, 0) + row["spend"]

    supplier_labels = [top_supplier_name[r["supplier_key"]] for r in top_suppliers] + [
        "Other suppliers"
    ]
    category_labels = sorted({cat for (_, cat) in supplier_to_category})
    warehouse_labels = ["Distribution Centre", "Regional Warehouse"]

    sankey = {
        "nodes": [{"name": n} for n in [*supplier_labels, *category_labels, *warehouse_labels]],
        "links": [
            {"source": s, "target": c, "value": round(v, 2)}
            for (s, c), v in supplier_to_category.items()
        ]
        + [
            {"source": c, "target": w, "value": round(v, 2)}
            for (c, w), v in category_to_warehouse.items()
        ],
    }

    by_category_rows = _resolve(
        "purchase_spend",
        dimensions=["product.category"],
        period_start=CURRENT_FY_START,
        period_end=CURRENT_FY_END,
    )
    by_category = sorted(
        (
            {"category": r["product_category"], "purchase_spend": r["purchase_spend"]}
            for r in by_category_rows
            if r["product_category"] is not None and r["purchase_spend"]
        ),
        key=lambda r: r["purchase_spend"],
        reverse=True,
    )

    monthly_rows = _resolve(
        "purchase_spend",
        dimensions=["date.year", "date.month"],
        period_start=HISTORY_START,
        period_end=HISTORY_END,
    )
    monthly_trend = sorted(
        (
            {
                "year": int(r["date_year"]),
                "month": int(r["date_month"]),
                "purchase_spend": r["purchase_spend"],
            }
            for r in monthly_rows
        ),
        key=lambda r: (r["year"], r["month"]),
    )

    return {
        "profile": "dev (scale factor 0.001)",
        "as_of": HISTORY_END,
        "kpis": kpis,
        "sankey": sankey,
        "by_category": by_category,
        "monthly_trend": monthly_trend,
    }


@app.get("/api/supplier-scorecard")
def supplier_scorecard() -> dict:
    kpis = {
        "active_suppliers": _mart(
            "SELECT COUNT(*) AS n FROM mart_procurement.procurement_supplier_scorecard"
        )[0]["n"],
        "suppliers_with_orders": _mart(
            "SELECT COUNT(*) AS n FROM mart_procurement.procurement_supplier_scorecard "
            "WHERE purchase_order_line_count > 0"
        )[0]["n"],
        "otif_pct": _scalar("otif_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END),
        "supplier_concentration_pct": _scalar(
            "supplier_concentration_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    top_suppliers = _mart("""
        SELECT
            supplier_name, country, purchase_spend_eur, otif_pct, fill_rate_pct,
            price_index_pct, quality_proxy_pct, overall_score, overall_rank
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE overall_score IS NOT NULL
        ORDER BY overall_rank
        LIMIT 15
    """)

    at_risk_suppliers = _mart("""
        SELECT
            supplier_name, country, purchase_spend_eur, otif_pct, fill_rate_pct,
            price_index_pct, quality_proxy_pct, overall_score, overall_rank
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE overall_score IS NOT NULL
        ORDER BY overall_rank DESC
        LIMIT 15
    """)

    # Reliability vs. price, sized by spend -- one bubble per supplier among
    # the 60 with the most spend, so the chart stays readable.
    bubble_rows = _mart("""
        SELECT supplier_name, otif_pct, price_index_pct, purchase_spend_eur
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE overall_score IS NOT NULL
        ORDER BY purchase_spend_eur DESC
        LIMIT 60
    """)

    return {
        "kpis": kpis,
        "top_suppliers": top_suppliers,
        "at_risk_suppliers": at_risk_suppliers,
        "reliability_vs_price": bubble_rows,
    }


@app.get("/api/lead-times")
def lead_times() -> dict:
    kpis = {
        "avg_lead_time_days": _scalar(
            "supplier_lead_time", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "lead_time_variability": _scalar(
            "lead_time_variability", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
    }

    # first_receipt_date_key, not receipt_date_key (last/final receipt):
    # docs/domains/procurement.md "Lead time is measured from order date to
    # first receipt date" -- a different question from OTIF's completion
    # check, which correctly uses the last/final receipt.
    distribution_rows = _mart("""
        SELECT
            CASE
                WHEN DATE_DIFF('day', od.calendar_date, frd.calendar_date) <= 7 THEN '0-7'
                WHEN DATE_DIFF('day', od.calendar_date, frd.calendar_date) <= 14 THEN '8-14'
                WHEN DATE_DIFF('day', od.calendar_date, frd.calendar_date) <= 21 THEN '15-21'
                WHEN DATE_DIFF('day', od.calendar_date, frd.calendar_date) <= 30 THEN '22-30'
                WHEN DATE_DIFF('day', od.calendar_date, frd.calendar_date) <= 45 THEN '31-45'
                ELSE '45+'
            END AS bucket,
            COUNT(*) AS line_count
        FROM core.fact_purchase_order_line AS f
        INNER JOIN core.dim_date AS od ON f.order_date_key = od.date_key
        INNER JOIN core.dim_date AS frd ON f.first_receipt_date_key = frd.date_key
        WHERE f.status = 'RECEIVED'
        GROUP BY 1
    """)
    bucket_order = {"0-7": 0, "8-14": 1, "15-21": 2, "22-30": 3, "31-45": 4, "45+": 5}
    distribution_rows.sort(key=lambda r: bucket_order[r["bucket"]])

    # Lead time (avg) x variability (stddev), sized by spend -- the charter's
    # "lead time distribution and variability per supplier" as one chart,
    # for the 60 suppliers with the most spend.
    variability_bubble = _mart("""
        SELECT supplier_name, avg_lead_time_days, lead_time_stddev_days, purchase_spend_eur
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE avg_lead_time_days IS NOT NULL
        ORDER BY purchase_spend_eur DESC
        LIMIT 60
    """)

    slowest_suppliers = _mart("""
        SELECT supplier_name, country, avg_lead_time_days, lead_time_stddev_days, purchase_spend_eur
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE avg_lead_time_days IS NOT NULL
        ORDER BY avg_lead_time_days DESC
        LIMIT 15
    """)

    return {
        "kpis": kpis,
        "distribution": distribution_rows,
        "variability_bubble": variability_bubble,
        "slowest_suppliers": slowest_suppliers,
    }


@app.get("/api/price-and-concentration")
def price_and_concentration() -> dict:
    registry = _state["registry"]
    ppv = registry["purchase_price_variance"]

    kpis = {
        "supplier_concentration_pct": _scalar(
            "supplier_concentration_pct", period_start=CURRENT_FY_START, period_end=CURRENT_FY_END
        ),
        "purchase_price_variance_blocked_reason": ppv.blocked_reason.strip(),
    }

    top10 = _mart("""
        SELECT s.supplier_name, SUM(m.received_amount_eur) AS spend
        FROM mart_procurement.procurement_spend_by_supplier_category_warehouse AS m
        INNER JOIN core.dim_supplier AS s ON m.supplier_key = s.supplier_key
        GROUP BY 1
        ORDER BY spend DESC
        LIMIT 10
    """)
    total_spend = _mart("""
        SELECT SUM(received_amount_eur) AS spend
        FROM mart_procurement.procurement_spend_by_supplier_category_warehouse
    """)[0]["spend"]
    top10_spend = sum(r["spend"] for r in top10)
    concentration_donut = [
        {"name": r["supplier_name"], "value": round(r["spend"], 2)} for r in top10
    ] + [{"name": "All other suppliers", "value": round(total_spend - top10_spend, 2)}]

    # Suppliers with enough volume (>= EUR 5,000 lifetime spend, comfortably
    # above the dev-scale noise floor for a single-order supplier) ranked by
    # how far price_index_pct sits from the 100 (peer-average) mark.
    price_leaders = _mart("""
        SELECT supplier_name, country, purchase_spend_eur, price_index_pct
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE price_index_pct IS NOT NULL AND purchase_spend_eur >= 5000
        ORDER BY price_index_pct ASC
        LIMIT 8
    """)
    price_laggards = _mart("""
        SELECT supplier_name, country, purchase_spend_eur, price_index_pct
        FROM mart_procurement.procurement_supplier_scorecard
        WHERE price_index_pct IS NOT NULL AND purchase_spend_eur >= 5000
        ORDER BY price_index_pct DESC
        LIMIT 8
    """)

    return {
        "kpis": kpis,
        "concentration_donut": concentration_donut,
        "price_leaders": price_leaders,
        "price_laggards": price_laggards,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
