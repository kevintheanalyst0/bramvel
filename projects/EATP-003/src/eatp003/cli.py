"""Command-line entry points for EATP-003.

uv run python -m eatp003.cli drift
uv run python -m eatp003.cli bootstrap-governance
"""

from __future__ import annotations

import argparse
import sys

from bramvel_platform.semantic.engine.registry import load_registry
from eatp003.catalog_parser import parse_catalog
from eatp003.drift import check_drift
from eatp003.governance import bootstrap, load_governance, save_governance


def _drift_command() -> int:
    registry = load_registry()
    rows = parse_catalog()
    findings = check_drift(rows, registry)
    if not findings:
        print("No drift: every catalog row matches its registry entry, columns included.")
        return 0
    print(f"{len(findings)} drift finding(s):\n")
    for finding in findings:
        print(f"[{finding.kind}] {finding.domain}/{finding.display_name}")
        print(f"    {finding.detail}\n")
    return 1


def _bootstrap_command() -> int:
    registry = load_registry()
    existing = load_governance()
    before = len(existing)
    records = bootstrap(registry, existing)
    save_governance(records)
    added = len(records) - before
    print(f"Governance file now has {len(records)} record(s) ({added} added, {before} untouched).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eatp003")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("drift", help="Report drift between kpi-catalog.md and the semantic registry.")
    sub.add_parser(
        "bootstrap-governance", help="Fill in default governance records for any new metric."
    )
    args = parser.parse_args(argv)

    if args.command == "drift":
        return _drift_command()
    if args.command == "bootstrap-governance":
        return _bootstrap_command()
    return 1


if __name__ == "__main__":
    sys.exit(main())
