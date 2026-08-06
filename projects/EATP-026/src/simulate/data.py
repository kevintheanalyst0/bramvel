"""Read-only access to the upstream marts this project chains together.

docs/architecture/platform.md: "Consumers read core and mart_* only."
EATP-026 reads `mart_pricing.*` (EATP-020) and `mart_inventory.
replenishment_policy` (EATP-019) exactly as any other consumption-layer
project would -- never the sibling projects' own outputs/*.parquet files,
which are dbt's private staging path for those marts, not a supported
integration point.

Grain notes carried over from upstream, since every downstream chain in
this project depends on them:
- `mart_pricing.elasticity_by_category` / `margin_simulation`: only
  categories with a negative point-estimate beta_price get a simulated
  margin curve (EATP-020's elasticity/simulate.py) -- 6 of 12 categories
  at this warehouse. The other 6 have a positive or statistically
  indistinguishable-from-zero point estimate; EATP-020's own README
  documents why (category price is a quantity-weighted average across
  thousands of idiosyncratically repriced SKUs). This project inherits
  that scope decision rather than inventing a demand-response model
  EATP-020 itself declined to produce.
- `mart_inventory.replenishment_policy`: Fresh Food is excluded entirely
  (cross-docked, no warehouse-held position -- EATP-019's eligibility.py)
  -- 11 of 12 categories.
- `mart_pricing.promotional_lift` / `promotion_scoring`: all 12
  categories.
"""

from __future__ import annotations

import duckdb
import polars as pl

from bramvel_platform.lib.db import get_duckdb_connection


def get_connection() -> duckdb.DuckDBPyConnection:
    return get_duckdb_connection(read_only=True)


def fetch_elasticity_by_category(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return con.execute("select * from mart_pricing.elasticity_by_category").pl()


def fetch_margin_simulation(con: duckdb.DuckDBPyConnection, category: str) -> pl.DataFrame:
    return con.execute(
        "select * from mart_pricing.margin_simulation where category = ? order by price_change_pct",
        [category],
    ).pl()


def fetch_promotional_lift(con: duckdb.DuckDBPyConnection, category: str) -> dict:
    row = con.execute(
        "select * from mart_pricing.promotional_lift where category = ?", [category]
    ).pl()
    if row.is_empty():
        raise ValueError(f"No measured promotional lift for category={category!r}")
    return row.row(0, named=True)


def fetch_promotion_scoring(con: duckdb.DuckDBPyConnection, category: str) -> dict:
    row = con.execute(
        "select * from mart_pricing.promotion_scoring where category = ?", [category]
    ).pl()
    if row.is_empty():
        raise ValueError(f"No promotion scoring data for category={category!r}")
    return row.row(0, named=True)


def fetch_replenishment_policy(con: duckdb.DuckDBPyConnection, category: str) -> pl.DataFrame:
    return con.execute(
        "select * from mart_inventory.replenishment_policy where category = ?", [category]
    ).pl()


def fetch_sku_revenue_ranking(
    con: duckdb.DuckDBPyConnection, category: str, year: int
) -> pl.DataFrame:
    """One row per product in `category` with a sale in `year`, ranked
    ascending by net-sales revenue -- the "bottom N by revenue" candidates
    an assortment-rationalisation scenario removes first. Single-year, not
    trailing history, to match EATP-020's own category-baseline convention
    (elasticity/simulate.py's `fetch_category_baseline`) and to reflect
    current performance rather than a 5-year average. `core.fact_sales_line`
    is the sales domain's line grain (docs/domains/sales.md); Net Sales and
    Gross Profit are the KPI catalog's headline revenue/margin metrics."""
    return con.execute(
        """
        select
            p.product_key,
            p.product_id,
            p.product_name,
            sum(f.net_sales_amount_eur) as net_sales_amount_eur,
            sum(f.net_sales_amount_eur - f.cost_amount_eur) as gross_profit_eur,
            sum(f.sold_quantity) as units_sold
        from core.fact_sales_line f
        inner join core.dim_product p on f.product_key = p.product_key
        inner join core.dim_date d on f.date_key = d.date_key
        where p.category = ? and d.year = ?
        group by 1, 2, 3
        order by net_sales_amount_eur asc
        """,
        [category, year],
    ).pl()


def list_price_change_categories(con: duckdb.DuckDBPyConnection) -> list[str]:
    return sorted(
        r[0]
        for r in con.execute(
            "select distinct category from mart_pricing.margin_simulation"
        ).fetchall()
    )


def list_promotion_categories(con: duckdb.DuckDBPyConnection) -> list[str]:
    return sorted(
        r[0]
        for r in con.execute(
            "select distinct category from mart_pricing.promotional_lift"
        ).fetchall()
    )


def list_inventory_categories(con: duckdb.DuckDBPyConnection) -> list[str]:
    return sorted(
        r[0]
        for r in con.execute(
            "select distinct category from mart_inventory.replenishment_policy"
        ).fetchall()
    )
