"""EATP-007's lineage explorer -- FastAPI API + static UI.

Serves entirely from the committed snapshot (`outputs/lineage_graph.json`,
written by `run_lineage.py`) -- no dbt manifest or live DuckDB connection at
request time, same principle as EATP-004's catalog and EATP-006's
scorecard. `docs/governance/visualization-guide.md`, EATP-007: "Primary:
lineage graph (source -> transformations -> destinations -> flow).
Virtually no traditional charts." -- the single view here is that graph,
plus a search box and an impact-analysis summary panel.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-007
REPO_ROOT = PROJECT_DIR.parents[1]
SRC = PROJECT_DIR / "src"
OUTPUTS_DIR = PROJECT_DIR / "outputs"
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

# Running this app with `--app-dir projects/EATP-007` (see README) puts this
# directory on sys.path, not the repo root -- `bramvel_platform` (the
# semantic registry) needs the latter. Same fix as EATP-003/app/main.py.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_package(unique_name: str, package_dir: Path):
    if unique_name in sys.modules:
        return sys.modules[unique_name]
    spec = importlib.util.spec_from_file_location(
        unique_name,
        package_dir / "__init__.py",
        submodule_search_locations=[str(package_dir)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


_load_package("eatp007_parser", SRC / "parser")
_load_package("eatp007_graph", SRC / "graph")

from eatp007_graph.graph import LineageGraph  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

_state: dict = {}


def _load() -> None:
    snapshot = json.loads((OUTPUTS_DIR / "lineage_graph.json").read_text())
    _state["graph"] = LineageGraph.from_dict(snapshot)
    _state["generated_at"] = snapshot.get("generated_at")
    _state["stats"] = snapshot.get("stats", {})


_load()

app = FastAPI(
    title="Bramvel Enterprise Data Lineage Framework",
    description="Column-level lineage from source system to dashboard, and impact analysis (EATP-007).",
)

# Layers that represent a physical relation (as opposed to a metric/measure/
# synthetic table-grain node) -- what "relations" search/list over.
_RELATION_LAYERS = {"raw", "stg", "core", "mart", "mdm", "seed"}
_LAYER_ORDER = ["raw", "seed", "mdm", "stg", "core", "table", "semantic", "powerbi"]


def _graph() -> LineageGraph:
    return _state["graph"]


@app.get("/api/stats")
def stats() -> dict:
    graph = _graph()
    by_layer: dict[str, int] = {}
    for node in graph.nodes.values():
        by_layer[node.layer] = by_layer.get(node.layer, 0) + 1
    relation_count = len({n.relation for n in graph.nodes.values() if n.relation})
    return {
        "generated_at": _state.get("generated_at"),
        "node_count": len(graph.nodes),
        "edge_count": len(graph.edges),
        "relation_count": relation_count,
        "by_layer": {layer: by_layer.get(layer, 0) for layer in _LAYER_ORDER},
        "build_seconds": _state.get("stats", {}).get("build_seconds"),
    }


@app.get("/api/relations")
def list_relations() -> list[dict]:
    graph = _graph()
    relations: dict[tuple[str, str], dict] = {}
    for node in graph.nodes.values():
        if node.layer not in _RELATION_LAYERS or not node.relation:
            continue
        key = (node.layer, node.relation)
        entry = relations.setdefault(
            key,
            {
                "layer": node.layer,
                "name": node.relation,
                "kind": node.kind,
                "source_system": node.source_system,
                "column_count": 0,
            },
        )
        entry["column_count"] += 1
    return sorted(relations.values(), key=lambda r: (_LAYER_ORDER.index(r["layer"]), r["name"]))


@app.get("/api/search")
def search(q: str = "") -> list[dict]:
    graph = _graph()
    query = q.strip().lower()
    if not query:
        return []
    results = []
    for node in graph.nodes.values():
        haystack = f"{node.label} {node.relation or ''} {node.column or ''}".lower()
        if query in haystack:
            results.append(
                {
                    "id": node.id,
                    "layer": node.layer,
                    "label": node.label,
                    "relation": node.relation,
                    "column": node.column,
                    "kind": node.kind,
                }
            )
    results.sort(key=lambda r: (len(r["label"]), r["label"]))
    return results[:50]


def _relation_column_ids(graph: LineageGraph, relation: str) -> set[str]:
    return {n.id for n in graph.nodes.values() if n.relation == relation and n.column}


@app.get("/api/relations/{relation}/lineage")
def relation_lineage(relation: str, direction: str = "upstream") -> dict:
    graph = _graph()
    seeds = _relation_column_ids(graph, relation)
    if not seeds:
        raise HTTPException(status_code=404, detail=f"Unknown relation: {relation}")

    reachable: set[str] = set(seeds)
    for seed in seeds:
        reachable |= set(graph.traverse(seed, direction).keys())

    result = graph.subgraph(reachable)
    result["seeds"] = sorted(seeds)
    result["direction"] = direction
    return result


@app.get("/api/nodes/{node_id:path}/lineage")
def node_lineage(node_id: str, direction: str = "upstream", max_depth: int | None = None) -> dict:
    graph = _graph()
    if node_id not in graph.nodes:
        raise HTTPException(status_code=404, detail=f"Unknown node: {node_id}")

    reachable = set(graph.traverse(node_id, direction, max_depth).keys())
    reachable.add(node_id)

    result = graph.subgraph(reachable)
    result["seeds"] = [node_id]
    result["direction"] = direction
    return result


@app.get("/api/nodes/{node_id:path}/impact")
def node_impact(node_id: str) -> dict:
    """Forward impact analysis, summarised by layer -- "what breaks if this
    column changes": every affected core/mart column, metric and Power BI
    measure, one count per layer plus the full label lists.
    """
    graph = _graph()
    if node_id not in graph.nodes:
        raise HTTPException(status_code=404, detail=f"Unknown node: {node_id}")

    forward = graph.traverse(node_id, "downstream")
    by_layer: dict[str, list[str]] = {}
    for other_id in forward:
        node = graph.nodes[other_id]
        by_layer.setdefault(node.layer, []).append(node.label)
    for labels in by_layer.values():
        labels.sort()

    return {
        "node_id": node_id,
        "label": graph.nodes[node_id].label,
        "total_affected": len(forward),
        "by_layer": by_layer,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
