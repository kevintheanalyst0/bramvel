#!/usr/bin/env python
"""CLI entry point for EATP-007's lineage build.

    uv run python projects/EATP-007/run_lineage.py

Needs a compiled dbt manifest and a built warehouse (see EATP-001's README).
Also reads projects/EATP-002/outputs/measures.dax if present, to extend
lineage into the generated Power BI measures -- harmless if that file is
stale or missing, `src/graph/build.py` just carries fewer `powerbi` nodes.

Loads `src/parser` and `src/graph` under collision-safe aliases in
`sys.modules` instead of putting their bare directory names on `sys.path` --
same reasoning as EATP-004's run_harvest.py: the whole `projects/` tree is
collected in one pytest session (pyproject.toml's testpaths), and this
script also runs standalone. `conftest.py` does the same thing for tests.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
REPO_ROOT = PROJECT_DIR.parents[1]
SRC = PROJECT_DIR / "src"


def _load_package(unique_name: str, package_dir: Path):
    spec = importlib.util.spec_from_file_location(
        unique_name,
        package_dir / "__init__.py",
        submodule_search_locations=[str(package_dir)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


# Running this file directly (not via `python -m` from the repo root) puts
# its own directory on sys.path, not the repo root -- `bramvel_platform`
# (the semantic registry) needs the latter. Same fix as EATP-003/app/main.py.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if "eatp007_parser" not in sys.modules:
    _load_package("eatp007_parser", SRC / "parser")
if "eatp007_graph" not in sys.modules:
    _load_package("eatp007_graph", SRC / "graph")

from eatp007_graph.build import build_graph  # noqa: E402
from eatp007_parser.manifest import load_manifest  # noqa: E402

DEFAULT_MANIFEST = REPO_ROOT / "bramvel_platform" / "transform" / "target" / "manifest.json"
DEFAULT_MEASURES = REPO_ROOT / "projects" / "EATP-002" / "outputs" / "measures.dax"
DEFAULT_OUTPUT = PROJECT_DIR / "outputs" / "lineage_graph.json"


def main() -> None:
    start = time.time()
    manifest = load_manifest(DEFAULT_MANIFEST)
    graph = build_graph(manifest, DEFAULT_MEASURES)
    elapsed = time.time() - start

    snapshot = graph.to_dict()
    snapshot["generated_at"] = manifest.generated_at
    snapshot["stats"] = {
        "node_count": len(graph.nodes),
        "edge_count": len(graph.edges),
        "build_seconds": round(elapsed, 2),
    }

    DEFAULT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUTPUT.write_text(json.dumps(snapshot, indent=2) + "\n")

    by_layer: dict[str, int] = {}
    for node in graph.nodes.values():
        by_layer[node.layer] = by_layer.get(node.layer, 0) + 1

    print(
        f"Built lineage graph in {elapsed:.2f}s: {len(graph.nodes)} nodes, {len(graph.edges)} edges"
    )
    print("By layer:", ", ".join(f"{layer}={count}" for layer, count in sorted(by_layer.items())))
    print(f"-> {DEFAULT_OUTPUT}")


if __name__ == "__main__":
    main()
