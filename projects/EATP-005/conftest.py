"""Makes `src/matching`, `src/survivorship`, `src/pipeline` and `src/measure`
importable for this project's own tests, under collision-safe aliases rather
than their bare directory names.

`EATP-005` is not a valid Python identifier (the hyphen), and the whole
`projects/` tree is collected in one pytest session (root `pyproject.toml`'s
`testpaths`), so a generic directory name like `matching` inserted onto
`sys.path` as-is would risk colliding with an identically-named module in a
different EATP project. Loading each package by file path under a
project-unique `sys.modules` key (mirroring `projects/EATP-004/conftest.py`)
avoids that without renaming the charter's required directories.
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


_load_package("eatp005_matching", _SRC / "matching")
_load_package("eatp005_survivorship", _SRC / "survivorship")
_load_package("eatp005_pipeline", _SRC / "pipeline")
_load_package("eatp005_measure", _SRC / "measure")
