import duckdb
import pytest

from bramvel_platform.lib.db import get_duckdb_connection
from bramvel_platform.semantic.engine.registry import load_registry


@pytest.fixture(scope="session")
def registry():
    return load_registry()


@pytest.fixture(scope="session")
def con():
    """Read-only connection to the dev warehouse.

    Skips (not fails) if the warehouse hasn't been built yet — CI runs
    `pytest -q` before `dbt build` (docs/architecture/physical.md), so a
    fresh checkout genuinely has no `core` schema at this point in the
    pipeline. These tests validate the semantic layer against a built
    warehouse; they are meaningless without one, so skipping is correct,
    not a workaround.
    """
    try:
        connection = get_duckdb_connection(read_only=True)
    except duckdb.IOException:
        pytest.skip("Warehouse file does not exist yet — run dbt build first.")
    schemas = {
        r[0]
        for r in connection.execute(
            "SELECT DISTINCT table_schema FROM information_schema.tables"
        ).fetchall()
    }
    if "core" not in schemas:
        connection.close()
        pytest.skip("`core` schema not built yet — run dbt build first.")
    yield connection
    connection.close()
