"""A plain directed graph over lineage nodes, plus backward/forward
traversal.

No graph library: docs/governance/stack.md names none, and an adjacency-list
walk in pure Python is more than fast enough at this project's scale
(hundreds of nodes, not millions) -- the charter's own acceptance criterion
is a 3-second UI render, not a 3-second traversal; traversal in practice
finishes in milliseconds (see tests/test_graph.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Node:
    id: str
    layer: (
        str  # "raw" | "stg" | "core" | "mart" | "mdm" | "seed" | "table" | "semantic" | "powerbi"
    )
    label: str
    relation: str | None = None  # e.g. "fact_sales_line" -- None for a metric/measure node
    column: str | None = None  # None for a relation-grain ("table") node, metric, or measure
    kind: str | None = None  # "dimension" | "fact" | "mart" | "mdm" | "metric" | "measure" | ...
    domain: str | None = None  # metric domain, e.g. "sales" -- metric/measure nodes only
    source_system: str | None = None  # pos/erp/crm/wms/tms/hris/reference/mdm -- raw/mdm nodes only
    constants: tuple[str, ...] = field(
        default_factory=tuple
    )  # literal expressions with no upstream


@dataclass(frozen=True)
class Edge:
    upstream: str  # node id
    downstream: str  # node id
    note: str | None = None


class LineageGraph:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self._upstream: dict[str, set[str]] = {}
        self._downstream: dict[str, set[str]] = {}
        self.edges: list[Edge] = []

    def add_node(self, node: Node) -> None:
        existing = self.nodes.get(node.id)
        if existing is not None:
            # constants accumulate (a column can have more than one literal
            # branch, e.g. dim_currency's two special-member rows); every
            # other field is stable across repeated additions of the same id.
            merged_constants = tuple(dict.fromkeys((*existing.constants, *node.constants)))
            node = (
                existing
                if merged_constants == existing.constants
                else _with_constants(existing, merged_constants)
            )
        self.nodes[node.id] = node
        self._upstream.setdefault(node.id, set())
        self._downstream.setdefault(node.id, set())

    def add_edge(self, upstream: str, downstream: str, note: str | None = None) -> None:
        if upstream not in self.nodes or downstream not in self.nodes:
            raise KeyError(f"add_edge requires both nodes to exist: {upstream!r} -> {downstream!r}")
        if downstream in self._downstream[upstream]:
            return
        self._downstream[upstream].add(downstream)
        self._upstream[downstream].add(upstream)
        self.edges.append(Edge(upstream, downstream, note))

    def upstream_of(self, node_id: str) -> set[str]:
        return self._upstream.get(node_id, set())

    def downstream_of(self, node_id: str) -> set[str]:
        return self._downstream.get(node_id, set())

    def traverse(
        self, node_id: str, direction: str, max_depth: int | None = None
    ) -> dict[str, int]:
        """Every node reachable from `node_id` (exclusive) by direction
        ("upstream" or "backward" walks edges backward toward sources;
        "downstream" or "forward" walks them forward toward mart/semantic/
        powerbi), mapped to the hop distance it was first reached at.
        """
        neighbours = (
            self.upstream_of if direction in ("upstream", "backward") else self.downstream_of
        )
        distances: dict[str, int] = {}
        frontier = [node_id]
        depth = 0
        while frontier and (max_depth is None or depth < max_depth):
            depth += 1
            next_frontier = []
            for current in frontier:
                for neighbour in neighbours(current):
                    if neighbour in distances or neighbour == node_id:
                        continue
                    distances[neighbour] = depth
                    next_frontier.append(neighbour)
            frontier = next_frontier
        return distances

    def subgraph(self, node_ids: set[str]) -> dict:
        """Nodes and edges restricted to `node_ids` -- both endpoints of an
        edge must be in the set for it to appear. Used to serialise "this
        node plus everything reachable from it" for the UI to render,
        without shipping the whole graph on every request.
        """
        nodes = [self.nodes[n] for n in node_ids if n in self.nodes]
        edges = [e for e in self.edges if e.upstream in node_ids and e.downstream in node_ids]
        return {
            "nodes": [_node_dict(n) for n in nodes],
            "edges": [{"upstream": e.upstream, "downstream": e.downstream} for e in edges],
        }

    def to_dict(self) -> dict:
        return {
            "nodes": [_node_dict(n) for n in self.nodes.values()],
            "edges": [{"upstream": e.upstream, "downstream": e.downstream} for e in self.edges],
        }

    @classmethod
    def from_dict(cls, data: dict) -> LineageGraph:
        graph = cls()
        for raw in data["nodes"]:
            graph.add_node(
                Node(
                    id=raw["id"],
                    layer=raw["layer"],
                    label=raw["label"],
                    relation=raw.get("relation"),
                    column=raw.get("column"),
                    kind=raw.get("kind"),
                    domain=raw.get("domain"),
                    source_system=raw.get("source_system"),
                    constants=tuple(raw.get("constants", ())),
                )
            )
        for raw in data["edges"]:
            graph.add_edge(raw["upstream"], raw["downstream"])
        return graph


def _node_dict(n: Node) -> dict:
    return {
        "id": n.id,
        "layer": n.layer,
        "label": n.label,
        "relation": n.relation,
        "column": n.column,
        "kind": n.kind,
        "domain": n.domain,
        "source_system": n.source_system,
        "constants": list(n.constants),
    }


def _with_constants(node: Node, constants: tuple[str, ...]) -> Node:
    return Node(
        id=node.id,
        layer=node.layer,
        label=node.label,
        relation=node.relation,
        column=node.column,
        kind=node.kind,
        domain=node.domain,
        source_system=node.source_system,
        constants=constants,
    )
