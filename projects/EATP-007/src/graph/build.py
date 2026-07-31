"""Assembles the full column-level lineage graph from the four sources
EATP-007's charter names: dbt's manifest/compiled SQL (`sql_lineage.py`),
the semantic layer registry (`semantic.py`), and the generated Power BI
measures (`powerbi.py`) -- `manifest.py` supplies the relation/column
vocabulary all three attach to.
"""

from __future__ import annotations

import re
from pathlib import Path

from eatp007_graph.graph import LineageGraph, Node
from eatp007_parser import powerbi, semantic
from eatp007_parser.manifest import Manifest, Relation
from eatp007_parser.sql_lineage import all_direct_edges

from bramvel_platform.semantic.engine.registry import load_registry


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _column_node_id(relation: Relation, column: str) -> str:
    return f"{relation.layer}:{relation.name}.{column}"


def _column_node(relation: Relation, column: str) -> Node:
    return Node(
        id=_column_node_id(relation, column),
        layer=relation.layer,
        label=f"{relation.name}.{column}",
        relation=relation.name,
        column=column,
        kind=relation.model_kind,
        source_system=relation.source_system,
    )


def _core_relation_by_name(manifest: Manifest, name: str) -> Relation | None:
    for relation in manifest.relations.values():
        if relation.kind == "model" and relation.layer == "core" and relation.name == name:
            return relation
    return None


def _add_sql_lineage(graph: LineageGraph, manifest: Manifest) -> None:
    for edge in all_direct_edges(manifest):
        downstream_relation = manifest.relations[edge.downstream.relation_id]
        downstream_node = _column_node(downstream_relation, edge.downstream.column)

        if edge.upstream is not None:
            graph.add_node(downstream_node)
            upstream_relation = manifest.relations[edge.upstream.relation_id]
            upstream_node = _column_node(upstream_relation, edge.upstream.column)
            graph.add_node(upstream_node)
            graph.add_edge(upstream_node.id, downstream_node.id)
        else:
            constant = (edge.note,) if edge.note else ()
            graph.add_node(
                Node(
                    id=downstream_node.id,
                    layer=downstream_node.layer,
                    label=downstream_node.label,
                    relation=downstream_node.relation,
                    column=downstream_node.column,
                    kind=downstream_node.kind,
                    source_system=downstream_node.source_system,
                    constants=constant,
                )
            )


def _add_semantic_layer(graph: LineageGraph, manifest: Manifest) -> dict[str, str]:
    """Adds every available metric as a node and wires its upstream edges.
    Returns the {display_name: metric_name} map `_add_powerbi` needs to join
    a DAX measure back to the metric it implements.
    """
    registry = load_registry()
    display_to_name = {}

    for metric in registry.values():
        if not metric.is_available:
            continue
        display_to_name[metric.display_name] = metric.name
        graph.add_node(
            Node(
                id=f"semantic:{metric.name}",
                layer="semantic",
                label=metric.display_name,
                kind="metric",
                domain=metric.domain,
            )
        )

    for metric_edge in semantic.all_metric_edges():
        metric_node_id = f"semantic:{metric_edge.metric}"
        if metric_edge.note and metric_edge.note.startswith("alias_of:"):
            graph.add_edge(f"semantic:{metric_edge.note.split(':', 1)[1]}", metric_node_id)
            continue
        if metric_edge.fact is None:
            continue  # a computed metric whose source function references no core table

        relation = _core_relation_by_name(manifest, metric_edge.fact)
        if relation is None:
            continue

        if metric_edge.column is None:
            # Table-level only (computed metric, see semantic.py's docstring):
            # route every column of the table through one shared table node,
            # so forward impact analysis from any of its columns still
            # reaches the metric, at the coarser grain that's actually known.
            table_node_id = f"table:{relation.name}"
            graph.add_node(
                Node(
                    id=table_node_id,
                    layer="table",
                    label=relation.name,
                    relation=relation.name,
                    kind=relation.model_kind,
                )
            )
            for column in relation.columns:
                column_node = _column_node(relation, column)
                graph.add_node(column_node)
                graph.add_edge(column_node.id, table_node_id)
            graph.add_edge(table_node_id, metric_node_id)
        else:
            column_node = _column_node(relation, metric_edge.column)
            graph.add_node(column_node)
            graph.add_edge(column_node.id, metric_node_id)

    return display_to_name


def _add_powerbi(
    graph: LineageGraph, manifest: Manifest, measures_path: Path, display_to_name: dict[str, str]
) -> None:
    if not measures_path.exists():
        return

    for measure_edge in powerbi.parse_measures(measures_path):
        measure_node_id = f"powerbi:{_slug(measure_edge.measure_display_name)}"
        graph.add_node(
            Node(
                id=measure_node_id,
                layer="powerbi",
                label=measure_edge.measure_display_name,
                kind="measure",
            )
        )

        metric_name = display_to_name.get(measure_edge.measure_display_name)
        if metric_name:
            graph.add_edge(f"semantic:{metric_name}", measure_node_id)

        relation = _core_relation_by_name(manifest, measure_edge.fact)
        if relation is None or measure_edge.column not in relation.columns:
            continue
        column_node = _column_node(relation, measure_edge.column)
        graph.add_node(column_node)
        graph.add_edge(column_node.id, measure_node_id)


def build_graph(manifest: Manifest, measures_path: Path) -> LineageGraph:
    graph = LineageGraph()
    _add_sql_lineage(graph, manifest)
    display_to_name = _add_semantic_layer(graph, manifest)
    _add_powerbi(graph, manifest, measures_path, display_to_name)
    return graph
