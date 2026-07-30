"""Orchestrates one harvest: cross-references dbt's `manifest.json`
(descriptions) with DuckDB's live information schema (row counts, types,
freshness) for every model in `core` and `mart_*` -- consumers never read
`raw`/`stg` (docs/architecture/platform.md), so this catalog doesn't either.

Produces a plain-dict snapshot (not `store/models.py`'s dataclasses --
`store/store.py` reads the JSON this writes back into those independently,
so nothing here needs to import the store package at all). `outputs/`'s own
`run_harvest.py` at the project root writes it to
`outputs/metadata_snapshot.json`.

Idempotent in the sense docs/engineering/etl.md means it (no append, no
accumulation): every run replaces the snapshot file in full, and tables are
sorted by `(schema, name)` so only `harvested_at` and any genuinely changed
physical stat differ between two runs against the same warehouse state.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import duckdb

from .manifest import parse_manifest
from .ownership import owner_for_schema
from .physical import table_stats
from .standard_columns import standard_description


def _in_scope(schema: str) -> bool:
    return schema == "core" or schema.startswith("mart_")


def run_harvest(manifest_path: Path, duckdb_path: Path) -> dict:
    models, dbt_generated_at = parse_manifest(manifest_path)
    models = [m for m in models if _in_scope(m.schema)]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        tables = []
        for model in sorted(models, key=lambda m: (m.schema, m.name)):
            stats = table_stats(con, model.schema, model.name)
            columns = []
            for c in stats.columns:
                doc = model.columns.get(c.name)
                description = doc.description if doc and doc.description else ""
                if not description:
                    description = standard_description(model.name, c.name) or ""
                columns.append(
                    {
                        "name": c.name,
                        "data_type": c.data_type,
                        "is_nullable": c.is_nullable,
                        "description": description,
                    }
                )
            tables.append(
                {
                    "schema": model.schema,
                    "name": model.name,
                    "kind": model.kind,
                    "description": model.description,
                    "materialization": model.materialization,
                    "owner_project": owner_for_schema(model.schema),
                    "row_count": stats.row_count,
                    "last_loaded_at": stats.last_loaded_at,
                    "columns": columns,
                }
            )
    finally:
        con.close()

    return {
        "harvested_at": datetime.now(UTC).isoformat(),
        "dbt_manifest_generated_at": dbt_generated_at,
        "tables": tables,
    }
