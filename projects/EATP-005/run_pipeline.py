#!/usr/bin/env python
"""CLI entry point for EATP-005's MDM pipeline.

    uv run python projects/EATP-005/run_pipeline.py

Loads `src/matching`, `src/survivorship` and `src/pipeline` under
collision-safe aliases in `sys.modules` instead of putting their bare
directory names on `sys.path` — same reasoning as
`projects/EATP-004/run_harvest.py` and this project's own `conftest.py`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
SRC = PROJECT_DIR / "src"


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


_load_package("eatp005_matching", SRC / "matching")
_load_package("eatp005_survivorship", SRC / "survivorship")
_load_package("eatp005_pipeline", SRC / "pipeline")

from eatp005_pipeline.build_customer_mdm import build_customer_mdm  # noqa: E402
from eatp005_pipeline.build_supplier_mdm import build_supplier_mdm  # noqa: E402

OUTPUT_PATH = PROJECT_DIR / "outputs" / "pipeline_summary.json"


def main() -> None:
    summary = {
        "customer": build_customer_mdm(),
        "supplier": build_supplier_mdm(),
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
