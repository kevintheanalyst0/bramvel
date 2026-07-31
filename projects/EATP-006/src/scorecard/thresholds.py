"""Threshold constants transcribed verbatim from docs/engineering/data-quality.md.

Single source of truth for these numbers is that file. If it changes, update
here in the same commit — do not let the two drift.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Threshold:
    warn_below: float | None = None
    fail_below: float | None = None
    fail_above: float | None = None
    warn_above: float | None = None

    def status(self, score: float) -> str:
        if self.fail_below is not None and score < self.fail_below:
            return "fail"
        if self.fail_above is not None and score > self.fail_above:
            return "fail"
        if self.warn_below is not None and score < self.warn_below:
            return "warn"
        if self.warn_above is not None and score > self.warn_above:
            return "warn"
        return "pass"


# All scores are expressed 0-100 (percent), including timeliness, so every
# dimension shares one status model — see dimensions.py for how each raw
# measurement (hours, variance %) is converted to a 0-100 score before this
# threshold is applied.
THRESHOLDS: dict[str, Threshold] = {
    "completeness": Threshold(warn_below=99.5, fail_below=98.0),
    "uniqueness": Threshold(fail_below=100.0),
    "validity": Threshold(fail_below=99.9),
    "referential_integrity": Threshold(fail_below=100.0),
    "consistency": Threshold(fail_below=100.0 - 0.1),  # <= 0.1% variance allowed
    "timeliness": Threshold(warn_below=100.0),  # any lateness warns, per doc (warn only, no fail)
    "accuracy": Threshold(fail_below=100.0 - 0.01),  # <= 0.01% variance allowed
}

DIMENSIONS = (
    "completeness",
    "uniqueness",
    "validity",
    "referential_integrity",
    "consistency",
    "timeliness",
    "accuracy",
)

TIMELINESS_WARN_HOURS = 26.0
REJECTED_ROWS_MAX_PCT = 1.0
