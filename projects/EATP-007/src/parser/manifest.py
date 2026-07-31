"""Reads dbt's `manifest.json` -- the one artefact that carries both the
dependency graph (`depends_on.nodes`, ADR-004: "most of EATP-007") and the
fully-rendered SQL each model actually runs (`compiled_code`, `ref()` and
Jinja already resolved to real relation names).

Builds a single lookup, `relation_index`, keyed by the physical
`(database, schema, identifier)` triple every model, source and seed
resolves to. `sql_lineage.py` needs this to turn a table sqlglot finds at
the bottom of one model's lineage tree (e.g. `stg_pos__sales_line`) back
into the manifest node that produces it, so lineage can be chased one more
hop upstream into *that* node's own compiled SQL.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

NodeKind = Literal["model", "source", "seed"]

# dbt's fqn is [<project>, "staging"|"core"|..., <folder>, <model>] for
# warehouse models. `_kind_from_fqn` in EATP-004's harvest (src/harvest/
# manifest.py) already classifies "dimensions"/"facts" -> dimension/fact;
# this project also needs the staging folder name itself (pos, erp, crm,
# wms, tms, hris, reference) as the source-system label, so it reimplements
# the small amount of fqn logic it needs rather than importing across
# projects.


@dataclass(frozen=True)
class Relation:
    """One physical table/view a dbt node resolves to."""

    unique_id: str
    kind: NodeKind
    database: str
    schema: str
    identifier: str
    name: str  # dbt's own name for the node, e.g. "fact_sales_line"
    layer: str  # "raw" | "stg" | "core" | "mart" | "seed"
    model_kind: str  # "dimension" | "fact" | "mart" | "mdm" | "seed" | "source" | "other"
    source_system: str | None  # e.g. "pos", "erp" -- only set for layer == "raw"
    columns: tuple[str, ...]
    compiled_code: str | None
    depends_on: tuple[str, ...]  # unique_ids of upstream nodes


@dataclass(frozen=True)
class Manifest:
    relations: dict[str, Relation]  # unique_id -> Relation
    relation_index: dict[tuple[str, str, str], str]  # (db, schema, identifier) -> unique_id
    generated_at: str | None

    def by_location(self, database: str, schema: str, identifier: str) -> Relation | None:
        uid = self.relation_index.get((database.lower(), schema.lower(), identifier.lower()))
        return self.relations.get(uid) if uid else None


def _layer_and_kind(node: dict, resource_type: NodeKind) -> tuple[str, str]:
    fqn = node.get("fqn", [])
    if resource_type == "seed":
        return "seed", "seed"
    if resource_type == "source":
        # `_sources.yml` groups tables under two source names: "raw" (the
        # seven simulated source systems) and "mdm" (EATP-005's Python
        # matching engine output -- not a source-system extract, see
        # `_sources.yml`'s own description of the "mdm" source block).
        if node.get("source_name") == "mdm":
            return "mdm", "mdm_source"
        return "raw", "source"
    # resource_type == "model"
    if len(fqn) >= 2 and fqn[1] == "staging":
        return "stg", "staging"
    if len(fqn) >= 3 and fqn[1] == "core":
        folder = fqn[2]
        model_kind = {"dimensions": "dimension", "facts": "fact", "mdm": "mdm"}.get(folder, "other")
        return "core", model_kind
    if len(fqn) >= 2 and fqn[1].startswith("mart_"):
        return "mart", "mart"
    return "other", "other"


def _stg_system_label(node: dict) -> str | None:
    """The source-system folder a staging model lives in
    (pos, erp, crm, wms, tms, hris, reference) -- fqn[2] on a "stg" model,
    e.g. ["bramvel_dwh", "staging", "pos", "stg_pos__sales_line"].

    A `raw` source's own fqn is useless for this: every raw table sits under
    the single dbt source named "raw" (fqn == [project, "staging", "raw",
    <table>]), so the actual originating system is only visible on the one
    staging model that reads it (etl.md: "One model per source table").
    """
    fqn = node.get("fqn", [])
    if len(fqn) >= 3 and fqn[1] == "staging" and fqn[2] != "raw":
        return fqn[2]
    return None


def load_manifest(path: Path) -> Manifest:
    data = json.loads(path.read_text())
    generated_at = data.get("metadata", {}).get("generated_at")

    relations: dict[str, Relation] = {}
    relation_index: dict[tuple[str, str, str], str] = {}
    raw_nodes: dict[str, dict] = {}  # unique_id -> raw dbt node, for the source-system pass below

    for resource_type, bucket in (
        ("model", data.get("nodes", {})),
        ("source", data.get("sources", {})),
        ("seed", data.get("nodes", {})),
    ):
        for uid, node in bucket.items():
            if node.get("resource_type") != resource_type:
                continue
            layer, model_kind = _layer_and_kind(node, resource_type)
            identifier = node.get("identifier") or node.get("alias") or node["name"]
            columns = tuple(node.get("columns", {}).keys())
            raw_nodes[uid] = node
            relations[uid] = Relation(
                unique_id=uid,
                kind=resource_type,
                database=node["database"],
                schema=node["schema"],
                identifier=identifier,
                name=node["name"],
                layer=layer,
                model_kind=model_kind,
                source_system="mdm" if layer == "mdm" else None,
                columns=columns,
                compiled_code=node.get("compiled_code"),
                depends_on=tuple(node.get("depends_on", {}).get("nodes", ())),
            )
            relation_index[
                (node["database"].lower(), node["schema"].lower(), identifier.lower())
            ] = uid

    # Second pass: label every raw source with the system of the one staging
    # model that reads it (see `_stg_system_label`).
    for uid, relation in relations.items():
        if relation.layer != "stg":
            continue
        system = _stg_system_label(raw_nodes[uid])
        if system is None:
            continue
        for upstream_uid in relation.depends_on:
            upstream = relations.get(upstream_uid)
            if upstream is not None and upstream.layer == "raw":
                relations[upstream_uid] = replace(upstream, source_system=system)

    return Manifest(relations=relations, relation_index=relation_index, generated_at=generated_at)


def models(manifest: Manifest) -> list[Relation]:
    return [r for r in manifest.relations.values() if r.kind == "model"]
