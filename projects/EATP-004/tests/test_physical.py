import duckdb
import pytest
from eatp004_harvest.physical import table_stats


@pytest.fixture()
def con(tmp_path):
    connection = duckdb.connect(str(tmp_path / "test.duckdb"))
    connection.execute("CREATE SCHEMA core")
    connection.execute("""
        CREATE TABLE core.dim_thing (
            thing_key BIGINT,
            thing_id VARCHAR,
            loaded_at TIMESTAMP
        )
    """)
    connection.execute("""
        INSERT INTO core.dim_thing VALUES
            (-1, 'unknown', TIMESTAMP '2026-01-01 00:00:00'),
            (1, 'a', TIMESTAMP '2026-07-01 12:00:00'),
            (2, 'b', TIMESTAMP '2026-07-15 09:30:00')
    """)
    connection.execute("""
        CREATE TABLE core.no_freshness_thing (
            thing_key BIGINT,
            note VARCHAR
        )
    """)
    connection.execute("INSERT INTO core.no_freshness_thing VALUES (1, 'x'), (2, 'y')")
    yield connection
    connection.close()


def test_row_count(con):
    stats = table_stats(con, "core", "dim_thing")
    assert stats.row_count == 3


def test_column_types_and_nullability(con):
    stats = table_stats(con, "core", "dim_thing")
    by_name = {c.name: c for c in stats.columns}
    assert by_name["thing_key"].data_type == "BIGINT"
    assert by_name["thing_id"].data_type == "VARCHAR"


def test_freshness_is_max_loaded_at(con):
    stats = table_stats(con, "core", "dim_thing")
    assert stats.last_loaded_at == "2026-07-15T09:30:00"


def test_freshness_is_none_without_loaded_at_column(con):
    stats = table_stats(con, "core", "no_freshness_thing")
    assert stats.last_loaded_at is None
    assert stats.row_count == 2
