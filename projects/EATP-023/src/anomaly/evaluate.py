"""Labelled-sample evaluation of `detector.detect`, per the charter's
acceptance criterion: "Anomaly detection has a stated false positive rate on
a labelled sample."

No real historical incident log exists to label against -- the warehouse is
synthetic and `docs/business/parameters.md` documents no anomaly calendar.
So the labelled sample here is itself synthetic, generated with known
injected shocks: a seeded `numpy.random.Generator` (`docs/governance/
stack.md`'s approved pattern for reproducible synthetic generation, ADR-010)
builds business-shaped weekly series -- a trend plus noise, occasionally
punctuated by a deliberate shock -- and labels exactly the shocked weeks as
the ground truth anomalies. This measures what the MAD/z=3.5 default
(`detector.MODIFIED_Z_THRESHOLD`) actually costs in false positives on data
with this shape, which is the honest thing available without a real labelled
incident log, not a claim about the true historical rate.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .detector import MIN_HISTORY_WEEKS, MODIFIED_Z_THRESHOLD, detect

TRAILING_WINDOW = 12  # matches generator.py's production window


@dataclass(frozen=True)
class EvalResult:
    n_series: int
    n_points_scored: int
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int

    @property
    def false_positive_rate(self) -> float:
        denom = self.false_positives + self.true_negatives
        return self.false_positives / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.true_positives + self.false_negatives
        return self.true_positives / denom if denom else 0.0

    @property
    def precision(self) -> float:
        denom = self.true_positives + self.false_positives
        return self.true_positives / denom if denom else 0.0


def _generate_labelled_series(
    rng: np.random.Generator,
    n_weeks: int,
    weekly_growth: float,
    noise_pct: float,
    shock_weeks: set[int],
    shock_magnitude_pct: tuple[float, float],
) -> tuple[list[float], set[int]]:
    """One series: a smooth trend + multiplicative noise, with a one-week
    shock (magnitude drawn from `shock_magnitude_pct`, random sign) injected
    at each index in `shock_weeks`. Mirrors how a real headline metric
    behaves -- gradual drift week to week, occasionally punctuated by a real
    step change (a promo, a stockout, a one-off cost) -- without claiming any
    specific number is a real historical event.
    """
    base = 100.0
    values = []
    level = base
    for week in range(n_weeks):
        level *= 1 + weekly_growth
        noisy = level * (1 + rng.normal(0, noise_pct))
        if week in shock_weeks:
            magnitude = rng.uniform(*shock_magnitude_pct)
            sign = rng.choice([-1, 1])
            noisy *= 1 + sign * magnitude
        values.append(noisy)
    return values, shock_weeks


def run_evaluation(
    seed: int = 20250101,
    n_series: int = 200,
    n_weeks: int = 26,
    noise_pct: float = 0.03,
    shock_rate: float = 0.08,
    shock_magnitude_pct: tuple[float, float] = (0.15, 0.40),
    threshold: float = MODIFIED_Z_THRESHOLD,
) -> EvalResult:
    """Generates `n_series` independent `n_weeks`-long labelled series and
    scores every week from `MIN_HISTORY_WEEKS` onward (earlier weeks have no
    baseline to compare against, so `detect` never flags them -- excluded
    from scoring rather than counted as free true negatives, which would
    understate the false positive rate).
    """
    rng = np.random.default_rng(seed)
    tp = fp = tn = fn = 0

    for _ in range(n_series):
        weekly_growth = rng.uniform(-0.01, 0.02)
        n_shocks = rng.binomial(n_weeks, shock_rate)
        shock_weeks = set(rng.choice(n_weeks, size=n_shocks, replace=False).tolist())
        values, labels = _generate_labelled_series(
            rng, n_weeks, weekly_growth, noise_pct, shock_weeks, shock_magnitude_pct
        )

        for week in range(MIN_HISTORY_WEEKS, n_weeks):
            window_start = max(0, week - TRAILING_WINDOW)
            history = values[window_start:week]
            result = detect(history, values[week], threshold=threshold)
            is_labelled_anomaly = week in labels

            if result.is_anomaly and is_labelled_anomaly:
                tp += 1
            elif result.is_anomaly and not is_labelled_anomaly:
                fp += 1
            elif not result.is_anomaly and is_labelled_anomaly:
                fn += 1
            else:
                tn += 1

    return EvalResult(
        n_series=n_series,
        n_points_scored=tp + fp + tn + fn,
        true_positives=tp,
        false_positives=fp,
        true_negatives=tn,
        false_negatives=fn,
    )


if __name__ == "__main__":
    result = run_evaluation()
    print(f"Series: {result.n_series}, points scored: {result.n_points_scored}")
    print(f"False positive rate: {result.false_positive_rate:.1%}")
    print(f"Recall: {result.recall:.1%}")
    print(f"Precision: {result.precision:.1%}")
