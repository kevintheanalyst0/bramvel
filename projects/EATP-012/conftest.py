"""Makes `src/clv` importable for this project's own tests, under a
collision-safe alias rather than its bare directory name -- same reasoning
as projects/EATP-004, EATP-006 and EATP-011's conftest.py: the whole
`projects/` tree is collected in one pytest session (root pyproject.toml's
testpaths), and a generic package name like `clv` risks colliding with
another EATP project's own module.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PROJECT_DIR = Path(__file__).resolve().parent
_SRC = _PROJECT_DIR / "src"
_REPO_ROOT = _PROJECT_DIR.parents[1]

# tests/conftest.py's warehouse_built fixture (and test_clv.py) import
# bramvel_platform directly -- not on sys.path by default outside the app's
# own uvicorn entry point (app/main.py inserts this itself; conftest.py
# collection runs before that).
sys.path.insert(0, str(_REPO_ROOT))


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


_load_package("eatp012_clv", _SRC / "clv")
