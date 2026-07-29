from pathlib import Path

from bramvel_platform.lib.db import (
    Settings,
    get_duckdb_connection,
    get_postgres_dsn,
    get_postgres_engine,
)


def test_settings_defaults_match_env_example():
    settings = Settings(_env_file=None)
    assert settings.postgres_host == "localhost"
    assert settings.postgres_port == 5432
    assert settings.postgres_db == "bramvel_ops"


def test_get_postgres_dsn_builds_expected_url():
    settings = Settings(
        _env_file=None,
        postgres_user="u",
        postgres_password="p",
        postgres_host="h",
        postgres_port=1234,
        postgres_db="d",
    )
    assert get_postgres_dsn(settings) == "postgresql+psycopg://u:p@h:1234/d"


def test_get_postgres_engine_is_lazy():
    settings = Settings(_env_file=None)
    engine = get_postgres_engine(settings)
    assert str(engine.url) == "postgresql+psycopg://bramvel:***@localhost:5432/bramvel_ops"


def test_get_duckdb_connection_creates_file(tmp_path):
    db_path = tmp_path / "nested" / "bramvel.duckdb"
    settings = Settings(_env_file=None, duckdb_path=str(db_path))

    conn = get_duckdb_connection(settings)
    try:
        assert Path(db_path).exists()
    finally:
        conn.close()
