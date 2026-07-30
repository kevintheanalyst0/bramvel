"""Makes `src/harvest` and `src/store` importable for this project's own
tests, under collision-safe aliases rather than their bare directory names.

Unlike most other EATP projects (see `projects/EATP-003/conftest.py`),
EATP-004's charter mandates the literal top-level paths `src/harvest/` and
`src/store/` -- generic enough names that inserting them onto `sys.path`
as-is would risk colliding with an identically-named module in a different
EATP project's own tests, since the whole `projects/` tree is collected in
one pytest session (root `pyproject.toml`'s `testpaths`). Loading each
package by file path under a project-unique `sys.modules` key (mirroring
how `projects/EATP-003/tests/test_app.py` already loads its own `app/`)
avoids that without renaming the charter's required directories.

`app/main.py` is NOT loaded here, for the same reason `app/main.py` itself
is never put on `sys.path` in EATP-003: every EATP project's FastAPI app
lives at the same relative path (`app/main.py`) and its tests load it by
file path directly instead.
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


_load_package("eatp004_store", _SRC / "store")
_load_package("eatp004_harvest", _SRC / "harvest")
