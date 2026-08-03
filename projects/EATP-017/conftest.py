"""Makes `src` (and its `features`/`models`/`backtest` subpackages)
importable for this project's own tests, under a collision-safe alias --
same reasoning as EATP-016's own conftest.py (and EATP-004/006/011/012/013/
015 before it): the whole `projects/` tree is collected in one pytest
session (root pyproject.toml's testpaths), and a generic name like `src`
risks colliding with another EATP project's own `src` package in the same
process.

Internal cross-package imports inside src/ use relative imports
(`from ..features.panel import ...`), so they resolve correctly under
whatever name this package is registered as -- this alias for pytest,
plain `src` on sys.path for the standalone scripts (run_backtest.py,
train_final.py, analyze_promo_uplift.py, check_calibration.py), which each
run in their own process and so need no alias at all.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PROJECT_DIR = Path(__file__).resolve().parent
_SRC = _PROJECT_DIR / "src"
_REPO_ROOT = _PROJECT_DIR.parents[1]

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


def _load_module(unique_name: str, file_path: Path):
    if unique_name in sys.modules:
        return sys.modules[unique_name]
    spec = importlib.util.spec_from_file_location(unique_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


_load_package("eatp017_src", _SRC)
_load_module("eatp017_app_main", _PROJECT_DIR / "app" / "main.py")
