import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection


@pytest.fixture(scope="session")
def warehouse_built():
    """Skips (not fails) if the dev warehouse or mart_procurement hasn't been
    built yet -- same convention as EATP-008/EATP-009's tests/conftest.py.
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
    if "core" not in schemas:
        pytest.skip("`core` schema not built yet — run dbt build first.")
    if "mart_procurement" not in schemas:
        pytest.skip("`mart_procurement` not built yet — run dbt build --select marts.procurement.")
    return True
