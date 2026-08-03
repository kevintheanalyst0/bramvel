import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection


@pytest.fixture(scope="session")
def warehouse_built():
    """Skips (not fails) if the dev warehouse hasn't been built yet -- same
    convention as EATP-008..015's tests/conftest.py.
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
    return True


@pytest.fixture(scope="session")
def mart_forecast_built(warehouse_built):
    con = get_duckdb_connection(read_only=True)
    schemas = {
        r[0]
        for r in con.execute(
            "SELECT DISTINCT table_schema FROM information_schema.tables"
        ).fetchall()
    }
    con.close()
    if "mart_forecast" not in schemas:
        pytest.skip(
            "`mart_forecast` not built yet — run "
            "projects/EATP-016/src/train_final.py then "
            "dbt build --select marts.forecast."
        )
    return True
