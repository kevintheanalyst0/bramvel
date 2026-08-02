import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection


@pytest.fixture(scope="session")
def warehouse_built():
    """Skips (not fails) if the dev warehouse or the marts this project
    reads (mart_sales, mart_inventory, mart_finance) haven't been built yet
    -- same convention as EATP-008/009/010/011/012/013's tests/conftest.py.
    """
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
    required = {"core", "mart_sales", "mart_inventory", "mart_finance"}
    missing = required - schemas
    if missing:
        pytest.skip(f"{missing} not built yet — run dbt build first.")
    return True
