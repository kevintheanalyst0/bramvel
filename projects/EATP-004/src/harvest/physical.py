"""Physical statistics straight from DuckDB's information schema -- row
counts, column types and freshness as the warehouse actually is right now,
independent of whatever dbt's manifest says.

dbt's `delete+insert` incremental strategy leaves `<model>__dbt_backup`
tables behind after a `--full-refresh`; those aren't real dbt models (they
never appear in `manifest.json`), so this module never sees them -- callers
only ever ask for a `(schema, table)` pair they already found in the
manifest.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb


@dataclass(frozen=True)
class ColumnStats:
    name: str
    data_type: str
    is_nullable: bool


@dataclass(frozen=True)
class TableStats:
    row_count: int
    last_loaded_at: str | None
    columns: list[ColumnStats]


def table_stats(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> TableStats:
    row_count = con.execute(f'SELECT count(*) FROM "{schema}"."{table}"').fetchone()[0]

    columns = [
        ColumnStats(name=r[0], data_type=r[1], is_nullable=r[2] == "YES")
        for r in con.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = ? AND table_name = ?
            ORDER BY ordinal_position
            """,
            [schema, table],
        ).fetchall()
    ]

    # `loaded_at` is a standard column on every conformed table
    # (docs/catalogs/conformed-dimensions.md), but this module stays
    # defensive -- a future mart_* model that omits it should degrade to
    # "freshness unknown", not crash the whole harvest.
    last_loaded_at = None
    if any(c.name == "loaded_at" for c in columns):
        value = con.execute(f'SELECT max(loaded_at) FROM "{schema}"."{table}"').fetchone()[0]
        last_loaded_at = value.isoformat() if value is not None else None

    return TableStats(row_count=row_count, last_loaded_at=last_loaded_at, columns=columns)
