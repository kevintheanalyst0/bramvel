"""Reads dbt's compiled `manifest.json` for model and column descriptions --
the one place those live (docs/engineering/etl.md: "Every dbt model carries
a schema.yml entry with a description..."). Physical facts (row counts,
types, freshness) come from DuckDB's live information schema instead, see
`physical.py` -- this project doesn't require a `dbt docs generate` run
(that would additionally produce `catalog.json`, which duplicates what the
information schema already gives us for free and can go stale between
harvests).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ColumnDoc:
    name: str
    description: str


@dataclass(frozen=True)
class ModelDoc:
    schema: str
    name: str
    kind: str  # "dimension" | "fact" | "mart"
    description: str
    materialization: str
    columns: dict[str, ColumnDoc] = field(default_factory=dict)


def _kind_from_fqn(fqn: list[str]) -> str:
    """dbt's fqn is ["<project>", "core", "dimensions"|"facts", "<model>"]
    for warehouse models, or something else entirely for a future
    `mart_<domain>` model -- this catalog doesn't need to know a mart's
    internal folder layout, only that it isn't a conformed dimension or fact.
    """
    if len(fqn) >= 2 and fqn[-2] in ("dimensions", "facts"):
        return fqn[-2][:-1]  # "dimensions" -> "dimension", "facts" -> "fact"
    return "mart"


def parse_manifest(path: Path) -> tuple[list[ModelDoc], str | None]:
    """Every dbt model in the manifest, plus the manifest's own
    `metadata.generated_at` timestamp (recorded in the snapshot so the UI
    can show how stale the underlying dbt build is, independent of when the
    harvest itself last ran).
    """
    data = json.loads(path.read_text())
    generated_at = data.get("metadata", {}).get("generated_at")

    models: list[ModelDoc] = []
    for node in data.get("nodes", {}).values():
        if node.get("resource_type") != "model":
            continue
        columns = {
            col_name: ColumnDoc(name=col_name, description=col.get("description", "") or "")
            for col_name, col in node.get("columns", {}).items()
        }
        models.append(
            ModelDoc(
                schema=node["schema"],
                name=node["name"],
                kind=_kind_from_fqn(node.get("fqn", [])),
                description=node.get("description", "") or "",
                materialization=node.get("config", {}).get("materialized", ""),
                columns=columns,
            )
        )
    return models, generated_at
