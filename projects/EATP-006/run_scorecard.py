#!/usr/bin/env python
"""CLI entry point for EATP-006's scorecard.

    uv run python projects/EATP-006/run_scorecard.py

Needs a built warehouse (bramvel.duckdb + dbt manifest.json) — see EATP-001's
README if they don't exist yet.

Loads `src/scorecard` under a collision-safe alias in `sys.modules` instead of
putting a bare `scorecard` on `sys.path` — same reasoning as EATP-004's
run_harvest.py: the whole `projects/` tree is collected in one pytest session
(pyproject.toml's testpaths), and this script also runs standalone.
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


if "eatp006_scorecard" not in sys.modules:
    _load_package("eatp006_scorecard", SRC / "scorecard")

from eatp006_scorecard.compute import compute_scorecard  # noqa: E402
from eatp006_scorecard.issues import write_issue_log  # noqa: E402


def main() -> None:
    snapshot = compute_scorecard()
    n_fail = sum(
        1 for t in snapshot["tables"].values() for s in t["statuses"].values() if s == "fail"
    )
    n_warn = sum(
        1 for t in snapshot["tables"].values() for s in t["statuses"].values() if s == "warn"
    )
    print(f"Scored {len(snapshot['tables'])} tables: {n_fail} fail, {n_warn} warn.")

    issues = write_issue_log(snapshot)
    print(f"Wrote {len(issues)} open issue(s) to {PROJECT_DIR / 'issue_log.md'}")


if __name__ == "__main__":
    main()
