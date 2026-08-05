"""Robust (median absolute deviation) z-score anomaly detection over a
metric's trailing weekly time series.

A plain mean/stddev z-score is itself distorted by the outlier it is trying
to detect -- one bad week drags the mean toward it and inflates the stddev,
making the next bad week look normal. The MAD-based "modified z-score"
(Iglewicz & Hoaglin, *How to Detect and Handle Outliers*, 1993) uses the
median and median absolute deviation instead, both robust to a handful of
extreme points, with 3.5 as the standard threshold. This is the well-known
default, not a value tuned to this warehouse's data -- see
`evaluate.py` for the labelled-sample measurement of what that default
actually costs in false positives on business-shaped series.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

MODIFIED_Z_THRESHOLD = 3.5
MAD_SCALE_CONSTANT = 0.6745  # makes MAD comparable to a standard deviation under normality
MIN_HISTORY_WEEKS = 8


@dataclass(frozen=True)
class AnomalyResult:
    current_value: float
    baseline_median: float | None
    modified_z: float | None
    is_anomaly: bool
    history_weeks: int


def detect(
    history: list[float | None],
    current_value: float,
    threshold: float = MODIFIED_Z_THRESHOLD,
    min_history_weeks: int = MIN_HISTORY_WEEKS,
) -> AnomalyResult:
    """`history` is the trailing weekly values immediately before the current
    week, oldest first, current week excluded from its own baseline (an
    anomaly is a deviation *from* the baseline, not a member of it).

    Fewer than `min_history_weeks` clean points never triggers an anomaly --
    there isn't enough evidence to call anything unusual yet. Same
    conservative stance EATP-022's follow-up carry-over takes: silence over
    a guess.
    """
    clean = [h for h in history if h is not None]
    if len(clean) < min_history_weeks:
        return AnomalyResult(
            current_value=current_value,
            baseline_median=None,
            modified_z=None,
            is_anomaly=False,
            history_weeks=len(clean),
        )

    median = statistics.median(clean)
    mad = statistics.median(abs(h - median) for h in clean)
    if mad == 0:
        # A perfectly flat trailing window (mad == 0) would make any nonzero
        # deviation an infinite z-score. Falling back to mean absolute
        # deviation keeps the score finite instead of flagging every tiny
        # wiggle off a flat baseline as a 3.5-sigma event.
        mad = statistics.mean(abs(h - median) for h in clean) or 1e-9

    modified_z = MAD_SCALE_CONSTANT * (current_value - median) / mad
    return AnomalyResult(
        current_value=current_value,
        baseline_median=median,
        modified_z=modified_z,
        is_anomaly=abs(modified_z) > threshold,
        history_weeks=len(clean),
    )
