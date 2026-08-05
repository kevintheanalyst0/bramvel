import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection

_REQUIRED_PRICING_TABLES = {
    "elasticity_by_category",
    "elasticity_by_sku",
    "margin_simulation",
    "promotional_lift",
    "pullforward",
    "cannibalization_pairs",
    "promotion_scoring",
}


@pytest.fixture(scope="session")
def warehouse_built():
    try:
        con = get_duckdb_connection(read_only=True)
    except duckdb.IOException:
        pytest.skip("Warehouse file does not exist yet — run dbt build first.")
    schemas = {
        r[0]
        for r in con.execute(
            "SELECT DISTINCT table_schema FROM information_schema.tables"
        ).fetchall()
    }
    con.close()
    if "core" not in schemas:
        pytest.skip("`core` schema not built yet — run dbt build first.")
    return True


@pytest.fixture(scope="session")
def mart_pricing_built(warehouse_built):
    con = get_duckdb_connection(read_only=True)
    tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart_pricing'"
        ).fetchall()
    }
    con.close()
    if not _REQUIRED_PRICING_TABLES.issubset(tables):
        pytest.skip(
            "`mart_pricing.*` not built yet — run "
            "projects/EATP-020/src/build_elasticity.py, "
            "projects/EATP-020/src/build_promotion.py, then "
            "dbt build --select marts.pricing."
        )
    return True
