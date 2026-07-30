#!/usr/bin/env python
"""CLI entry point for EATP-004's harvest.

    uv run python projects/EATP-004/run_harvest.py

Loads `src/harvest` and `src/store` under collision-safe aliases in
`sys.modules` instead of putting their bare directory names on `sys.path`.
Why: the charter mandates the literal top-level directory names
`src/harvest/` and `src/store/` (unlike most other EATP projects, which
nest everything under one project-specific package -- see
`projects/EATP-003/conftest.py`'s docstring for the general reasoning).
Since the whole `projects/` tree is collected in one pytest session
(`pyproject.toml`'s `testpaths`) and this same script also runs standalone,
importing bare `harvest`/`store` names would risk colliding with an
identically-named module in a different EATP project someday. `conftest.py`
does the same thing for the test session.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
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


if "eatp004_harvest" not in sys.modules:
    _load_package("eatp004_harvest", SRC / "harvest")

from eatp004_harvest.run import run_harvest  # noqa: E402

DEFAULT_MANIFEST = (
    PROJECT_DIR.parents[1] / "bramvel_platform" / "transform" / "target" / "manifest.json"
)
DEFAULT_DUCKDB = PROJECT_DIR.parents[1] / "bramvel_platform" / "warehouse" / "bramvel.duckdb"
DEFAULT_OUTPUT = PROJECT_DIR / "outputs" / "metadata_snapshot.json"


def main() -> None:
    import json

    snapshot = run_harvest(DEFAULT_MANIFEST, DEFAULT_DUCKDB)
    DEFAULT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUTPUT.write_text(json.dumps(snapshot, indent=2) + "\n")

    documented = sum(1 for t in snapshot["tables"] if t["description"])
    print(
        f"Harvested {len(snapshot['tables'])} tables ({documented} with a description) "
        f"-> {DEFAULT_OUTPUT}"
    )


if __name__ == "__main__":
    main()
