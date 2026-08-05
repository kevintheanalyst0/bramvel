"""Temporal train/test split -- charter acceptance criterion: "Evaluation
uses a temporal split -- train on earlier periods, test on later."

Test window is the trailing quarter of the warehouse's history
(2025-10-01 to `HISTORY_END`), the last full quarter available and large
enough at `dev` scale to evaluate against (~5,700 identified customers,
~188,000 lines -- see README's "Design decisions" for the measured count).
"""

from __future__ import annotations

from datetime import date

from bramvel_platform.lib.parameters import HISTORY_END

TRAIN_END = date(2025, 9, 30)
TEST_START = date(2025, 10, 1)
TEST_END = HISTORY_END
