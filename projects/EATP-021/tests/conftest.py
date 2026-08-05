import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection


@pytest.fixture(scope="session")
def warehouse_built():
    """Skips (not fails) if the dev warehouse hasn't been built yet -- same
    convention as EATP-008..020's tests/conftest.py.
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
def volume_forecast_built(warehouse_built):
    con = get_duckdb_connection(read_only=True)
    tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart_operations'"
        ).fetchall()
    }
    con.close()
    if "volume_forecast" not in tables:
        pytest.skip(
            "`mart_operations.volume_forecast` not built yet — run "
            "projects/EATP-021/src/train_final.py then "
            "dbt build --select marts.operations.volume_forecast."
        )
    return True
