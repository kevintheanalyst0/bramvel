"""Data model for a metadata snapshot: one row per warehouse table (`core`
and `mart_*` only -- consumers never read `raw`/`stg`, per
docs/architecture/platform.md), one row per column within it.

`harvest/run.py` populates a snapshot with this exact shape but never
imports these dataclasses -- it writes plain JSON, and this module reads it
back. That keeps the store usable with zero dependency on dbt or DuckDB at
request time (see store.py's docstring).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ColumnEntry:
    name: str
    data_type: str
    is_nullable: bool
    description: str


@dataclass(frozen=True)
class TableEntry:
    schema: str
    name: str
    kind: str  # "dimension" | "fact" | "mart"
    description: str
    materialization: str
    owner_project: str
    row_count: int
    last_loaded_at: str | None  # ISO timestamp; None if the table has no loaded_at rows
    columns: list[ColumnEntry] = field(default_factory=list)

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self.name}"

    def matches(self, query: str) -> bool:
        """Whether a search term matches this table's own fields or any of
        its columns -- the acceptance criterion is "search returns a column
        by partial name", so a column-name hit must surface its parent table.
        """
        q = query.lower().strip()
        if not q:
            return True
        if q in self.name.lower() or q in self.description.lower():
            return True
        return any(q in c.name.lower() or q in c.description.lower() for c in self.columns)


@dataclass(frozen=True)
class Snapshot:
    harvested_at: str
    dbt_manifest_generated_at: str | None
    tables: list[TableEntry]
