"""EATP-020's Pricing Optimization dashboard -- FastAPI + Apache ECharts.

Reads `mart_pricing.*` (this project's own marts, read_parquet'd from
projects/EATP-020/outputs/ -- same precedent EATP-016/017/018/019 set for
a model output that is not a plain SQL aggregation of `core`).
docs/architecture/platform.md's "Consumers read core and mart_* only"
still holds for the mart itself.

visualization-guide.md's EATP-020 mapping: "Primary: elasticity curve,
price, demand, margin, optimal point" -- mapped here as a demand-vs-
price-change line chart per category (buildLineChart, per
docs/governance/design-system.md's "no hand-rolled ECharts config" rule),
with price/margin/optimal-point surfaced as a KPI row next to it rather
than crammed into a second y-axis.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-020
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Pricing Optimization",
    description="EATP-020 -- Price elasticity, promotional effectiveness and margin opportunity.",
    lifespan=lifespan,
)


def _query(sql: str, params: list | None = None) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql, params or [])
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def _mart_tables() -> set[str]:
    schemas = {
        r["table_schema"]
        for r in _query("select distinct table_schema from information_schema.tables")
    }
    if "mart_pricing" not in schemas:
        return set()
    return {
        r["table_name"]
        for r in _query(
            "select table_name from information_schema.tables where table_schema = 'mart_pricing'"
        )
    }


_REQUIRED_TABLES = {
    "elasticity_by_category",
    "elasticity_by_sku",
    "margin_simulation",
    "promotional_lift",
    "pullforward",
    "cannibalization_pairs",
    "promotion_scoring",
}


@app.get("/api/meta")
def meta() -> dict:
    tables = _mart_tables()
    built = _REQUIRED_TABLES.issubset(tables)
    summary = None
    if built:
        summary = _query("""
            select
                (select count(*) from mart_pricing.elasticity_by_category) as n_categories,
                (select count(*) filter (where beta_price < 0)
                    from mart_pricing.elasticity_by_category) as n_negative_categories,
                (select count(*) from mart_pricing.elasticity_by_sku) as n_key_skus,
                (select count(*) from mart_pricing.cannibalization_pairs where usable) as n_substitute_pairs,
                (select count(*) from mart_pricing.promotion_scoring where is_underperforming)
                    as n_underperforming_categories,
                (select coalesce(sum(margin_change_eur), 0)
                    from mart_pricing.margin_simulation where is_optimal) as total_margin_opportunity_eur
        """)[0]
    return {
        "available": built,
        "history_start": str(HISTORY_START),
        "history_end": str(HISTORY_END),
        "profile": "dev",
        "summary": summary,
    }


@app.get("/api/elasticity/categories")
def elasticity_categories() -> dict:
    rows = _query("""
        select category, beta_price, ci_low, ci_high, p_value, r_squared, n_obs, is_plausible, note
        from mart_pricing.elasticity_by_category
        order by beta_price
    """)
    return {"available": bool(rows), "rows": rows}


@app.get("/api/elasticity/sku")
def elasticity_sku() -> dict:
    rows = _query("""
        select category, product_id, product_name, beta_price, ci_low, ci_high, p_value, n_obs, is_plausible
        from mart_pricing.elasticity_by_sku
        order by category, beta_price
    """)
    return {"available": bool(rows), "rows": rows}


@app.get("/api/margin-curve")
def margin_curve(category: str) -> dict:
    rows = _query(
        """
        select price_change_pct, price_eur, quantity, revenue_eur, margin_eur, margin_change_eur, is_optimal
        from mart_pricing.margin_simulation
        where category = ?
        order by price_change_pct
        """,
        [category],
    )
    return {"available": bool(rows), "rows": rows}


@app.get("/api/promotion/lift")
def promotion_lift() -> dict:
    rows = _query("""
        select category, n_promo_lines, n_nonpromo_lines, mean_qty_promo, mean_qty_nonpromo,
            incremental_units_per_promo_line, p_value, estimated_uplift_ratio, documented_uplift_ratio
        from mart_pricing.promotional_lift
        order by category
    """)
    return {"available": bool(rows), "rows": rows}


@app.get("/api/promotion/pullforward")
def promotion_pullforward() -> dict:
    rows = _query("""
        select category, gross_lift_coef, gross_lift_p_value, post_promo_coef, post_promo_p_value,
            net_lift_coef, post_window_weeks
        from mart_pricing.pullforward
        order by category
    """)
    return {"available": bool(rows), "rows": rows}


@app.get("/api/promotion/scoring")
def promotion_scoring() -> dict:
    rows = _query("""
        select category, n_promo_lines, incremental_units_per_promo_line, unit_margin_normal,
            unit_margin_promo, gross_promo_margin_eur, pullforward_cost_eur, net_promo_margin_eur,
            is_underperforming
        from mart_pricing.promotion_scoring
        order by net_promo_margin_eur
    """)
    return {"available": bool(rows), "rows": rows}


@app.get("/api/promotion/cannibalization")
def promotion_cannibalization() -> dict:
    rows = _query("""
        select subcategory_id, category, product_a_id, product_a_name, product_b_id, product_b_name,
            n_overlap_months, usable, cross_effect_coef, ci_low, ci_high, p_value
        from mart_pricing.cannibalization_pairs
        order by category
    """)
    return {"available": bool(rows), "rows": rows}


app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
