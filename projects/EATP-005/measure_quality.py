#!/usr/bin/env python
"""CLI entry point for EATP-005's match-quality measurement.

    uv run python projects/EATP-005/measure_quality.py

Runs the matching engines fresh against the current customer/product master
and scores the result against the generator's ground truth — never used to
match, only to measure (see the charter's notes and `src/measure/`'s
docstrings). Writes `outputs/measurement_summary.json`, the source for the
figures in `README.md`'s Results section.

Loads `src/matching`, `src/survivorship`, `src/pipeline` and `src/measure`
under collision-safe aliases in `sys.modules` instead of putting their bare
directory names on `sys.path` — same reasoning as `run_pipeline.py`.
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
_load_package("eatp005_measure", SRC / "measure")

from eatp005_matching.customer_matching import build_crosswalk, match_customers  # noqa: E402
from eatp005_measure.evaluate_customer_matches import (  # noqa: E402
    evaluate as evaluate_customer_matches,
)
from eatp005_measure.evaluate_customer_matches import (  # noqa: E402
    load_ground_truth_pairs,
)
from eatp005_measure.evaluate_product_resolution import (  # noqa: E402
    evaluate as evaluate_product_resolution,
)
from eatp005_pipeline.build_customer_mdm import current_customers  # noqa: E402

OUTPUT_PATH = PROJECT_DIR / "outputs" / "measurement_summary.json"


def measure_customer_quality() -> dict:
    """Precision/recall against ground truth, plus the charter's headline
    metric: the duplicate customer rate before and after MDM.

    Baseline is every customer_id ground truth records as a duplicate
    registration, as a share of the current customer base -- the same
    definition `docs/domains/customer.md` uses for the documented 3.2%.
    Residual is the share whose duplicate was never resolved to its true
    golden id (a false negative) -- the customers the charter's <0.3%
    threshold is actually about.
    """
    customers = current_customers()
    total_customers = len(customers)
    crosswalk_rows = build_crosswalk(customers, match_customers(customers))
    scores = evaluate_customer_matches(crosswalk_rows)

    true_pairs = load_ground_truth_pairs()
    predicted_pairs = {
        (row["source_customer_id"], row["golden_customer_id"])
        for row in crosswalk_rows
        if not row["is_canonical"]
    }
    false_negative_pairs = true_pairs - predicted_pairs

    baseline_duplicate_rate = round(len(true_pairs) / total_customers, 4)
    residual_duplicate_rate = round(len(false_negative_pairs) / total_customers, 4)

    return {
        "total_customers": total_customers,
        **scores,
        "baseline_duplicate_rate": baseline_duplicate_rate,
        "residual_duplicate_rate": residual_duplicate_rate,
    }


def main() -> None:
    summary = {
        "customer": measure_customer_quality(),
        "product": evaluate_product_resolution(),
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
