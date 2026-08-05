import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection

_REQUIRED_PRICING_TABLES = {
    "elasticity_by_category",
    "margin_simulation",
    "promotional_lift",
    "promotion_scoring",
    "cannibalization_pairs",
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
def marts_built(warehouse_built):
    con = get_duckdb_connection(read_only=True)
    pricing_tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart_pricing'"
        ).fetchall()
    }
    inventory_tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart_inventory'"
        ).fetchall()
    }
    con.close()
    missing_pricing = _REQUIRED_PRICING_TABLES - pricing_tables
    if missing_pricing or "replenishment_policy" not in inventory_tables:
        pytest.skip(
            "EATP-019/020 marts not fully built yet — run their build_*.py "
            "scripts then `dbt build --select marts.pricing marts.inventory.replenishment_policy`."
        )
    return True
