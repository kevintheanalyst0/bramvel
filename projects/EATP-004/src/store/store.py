"""In-memory metadata store, built from a harvested snapshot file (see
`harvest/run.py`). Nothing downstream of this module -- the FastAPI app,
tests -- talks to dbt artefacts or DuckDB directly; only the harvester does.
That mirrors docs/architecture/platform.md's layer rule ("no layer
skipping") and, practically, means the app and its tests never need a live
warehouse or a freshly-built dbt project to run -- only the committed
snapshot file.
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import ColumnEntry, Snapshot, TableEntry

DEFAULT_SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "outputs" / "metadata_snapshot.json"


def _table_from_dict(d: dict) -> TableEntry:
    return TableEntry(
        schema=d["schema"],
        name=d["name"],
        kind=d["kind"],
        description=d["description"],
        materialization=d["materialization"],
        owner_project=d["owner_project"],
        row_count=d["row_count"],
        last_loaded_at=d["last_loaded_at"],
        columns=[ColumnEntry(**c) for c in d["columns"]],
    )


def load_snapshot(path: Path = DEFAULT_SNAPSHOT_PATH) -> Snapshot:
    data = json.loads(path.read_text())
    return Snapshot(
        harvested_at=data["harvested_at"],
        dbt_manifest_generated_at=data["dbt_manifest_generated_at"],
        tables=[_table_from_dict(t) for t in data["tables"]],
    )


class MetadataStore:
    def __init__(self, snapshot: Snapshot):
        self._snapshot = snapshot

    @classmethod
    def from_file(cls, path: Path = DEFAULT_SNAPSHOT_PATH) -> MetadataStore:
        return cls(load_snapshot(path))

    @property
    def harvested_at(self) -> str:
        return self._snapshot.harvested_at

    @property
    def dbt_manifest_generated_at(self) -> str | None:
        return self._snapshot.dbt_manifest_generated_at

    @property
    def tables(self) -> list[TableEntry]:
        return list(self._snapshot.tables)

    def get(self, schema: str, name: str) -> TableEntry | None:
        return next(
            (t for t in self._snapshot.tables if t.schema == schema and t.name == name), None
        )

    def search(
        self,
        query: str = "",
        schema: str | None = None,
        owner_project: str | None = None,
        kind: str | None = None,
    ) -> list[TableEntry]:
        results = self._snapshot.tables
        if schema:
            results = [t for t in results if t.schema == schema]
        if owner_project:
            results = [t for t in results if t.owner_project == owner_project]
        if kind:
            results = [t for t in results if t.kind == kind]
        if query:
            results = [t for t in results if t.matches(query)]
        return results

    def schemas(self) -> list[str]:
        return sorted({t.schema for t in self._snapshot.tables})

    def owners(self) -> list[str]:
        return sorted({t.owner_project for t in self._snapshot.tables})

    def coverage(self) -> dict:
        tables = self._snapshot.tables
        total_columns = sum(len(t.columns) for t in tables)
        documented_columns = sum(1 for t in tables for c in t.columns if c.description)
        return {
            "total_tables": len(tables),
            "documented_tables": sum(1 for t in tables if t.description),
            "total_columns": total_columns,
            "documented_columns": documented_columns,
        }
