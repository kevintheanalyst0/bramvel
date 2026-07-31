"""Makes `src/parser` and `src/graph` importable for this project's own
tests, under collision-safe aliases rather than their bare directory names --
same reasoning as `projects/EATP-004/conftest.py`: the whole `projects/` tree
is collected in one pytest session (root `pyproject.toml`'s `testpaths`), so
generic package names like `parser` or `graph` risk colliding with another
EATP project's own module.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"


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


_load_package("eatp007_parser", _SRC / "parser")
_load_package("eatp007_graph", _SRC / "graph")
