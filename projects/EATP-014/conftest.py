"""Makes `app/main` importable for this project's own tests, under a
collision-safe alias rather than its bare module name -- same reasoning as
EATP-008/009/011/013's conftest.py: the whole `projects/` tree is collected in
one pytest session (root pyproject.toml's testpaths), and every EATP-0XX
dashboard has its own `app/main.py` (docs/adr/ADR-015-replace-powerbi-with-
echarts.md), so a bare `app.main` import would resolve to whichever
project's conftest ran first. Importing main.py here (before tests/conftest.py
runs) also puts the repo root on sys.path as a side effect, since main.py
does that itself -- required for `from bramvel_platform.lib.db import
get_duckdb_connection` in tests/conftest.py's warehouse_built fixture.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent / "app"


def _load_module(unique_name: str, file_path: Path):
    if unique_name in sys.modules:
        return sys.modules[unique_name]
    spec = importlib.util.spec_from_file_location(unique_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


_load_module("eatp014_app_main", _APP_DIR / "main.py")
