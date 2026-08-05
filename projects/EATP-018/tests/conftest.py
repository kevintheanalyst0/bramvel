import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection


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
def mart_customer_rfm_built(warehouse_built):
    con = get_duckdb_connection(read_only=True)
    tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart_customer'"
        ).fetchall()
    }
    con.close()
    if "customer_rfm" not in tables:
        pytest.skip("`mart_customer.customer_rfm` not built yet — run EATP-012's dbt build first.")
    return True


@pytest.fixture(scope="session")
def mart_customer_segment_built(warehouse_built):
    con = get_duckdb_connection(read_only=True)
    tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart_customer'"
        ).fetchall()
    }
    con.close()
    if "customer_segment" not in tables:
        pytest.skip(
            "`mart_customer.customer_segment` not built yet — run "
            "projects/EATP-018/src/run_pipeline.py then "
            "dbt build --select marts.customer.customer_segment."
        )
    return True
