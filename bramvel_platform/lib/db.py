"""DuckDB and PostgreSQL connections, configured from environment variables.

No connection strings or paths are hardcoded here — see `.env.example` for the
variables this module reads.
"""

from pathlib import Path

import duckdb
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "bramvel"
    postgres_password: str = ""
    postgres_db: str = "bramvel_ops"
    duckdb_path: str = "bramvel_platform/warehouse/bramvel.duckdb"


def get_settings() -> Settings:
    return Settings()


def get_postgres_dsn(settings: Settings | None = None) -> str:
    """PostgreSQL DSN in SQLAlchemy/psycopg format."""
    settings = settings or get_settings()
    return (
        f"postgresql+psycopg://{settings.postgres_user}:{settings.postgres_password}"
        f"@{settings.postgres_host}:{settings.postgres_port}/{settings.postgres_db}"
    )


def get_postgres_engine(settings: Settings | None = None) -> Engine:
    """A SQLAlchemy engine for the operational PostgreSQL database.

    Lazy — does not connect until first used.
    """
    return create_engine(get_postgres_dsn(settings))


def get_duckdb_connection(
    settings: Settings | None = None, read_only: bool = False
) -> duckdb.DuckDBPyConnection:
    """A DuckDB connection at the configured warehouse path.

    Creates parent directories if needed; DuckDB creates the file itself.
    `read_only=True` lets several consumers (e.g. the semantic layer API)
    open the same warehouse file concurrently without taking its write lock.
    """
    settings = settings or get_settings()
    path = Path(settings.duckdb_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(path), read_only=read_only)
