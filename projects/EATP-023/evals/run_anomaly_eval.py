"""Runs the labelled-sample anomaly evaluation and prints the false positive
rate / recall / precision this project's README states -- the charter's
"Anomaly detection has a stated false positive rate on a labelled sample"
acceptance criterion, reproducible by anyone.

    uv run python projects/EATP-023/evals/run_anomaly_eval.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from src.anomaly.evaluate import run_evaluation  # noqa: E402

if __name__ == "__main__":
    result = run_evaluation()
    print(f"Series: {result.n_series}, weekly points scored: {result.n_points_scored}")
    print(f"False positive rate: {result.false_positive_rate:.1%}")
    print(f"Recall:              {result.recall:.1%}")
    print(f"Precision:           {result.precision:.1%}")
