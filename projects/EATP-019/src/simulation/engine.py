"""Periodic-review inventory simulation for one SKU-store series.

Simplification, documented as a limitation in README.md: replenishment is
modelled as review-and-receive in a single step every `review_weeks`
weeks (rounded to the nearest whole week -- weekly is the finest grain
the underlying data supports). This matches policy/lead_time.py's own
`REVIEW_PERIOD_WEEKS = 1.0`: that module already treats the review
interval and the DC-to-store transfer time as one measured protection
interval rather than two separate stages, so the simulation mirrors it
with a single review-and-receive step instead of a separate order/ship/
receive pipeline.

Demand history is fact_sales_line's raw `sold_quantity`, not the
censoring-corrected series EATP-017's own pipeline computes privately
(never published to a mart) -- the same simplification EATP-017's own
dashboard documents for its heatmap ("good enough for a display cell").
Consequence here: a past stockout week's suppressed sales understate what
the policy actually had to serve, so the achieved service level this
backtest reports is a mild upper bound on what the policy would achieve
against true, uncensored demand. Documented as a limitation in README.md,
not silently assumed away.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SimulationResult:
    weeks_simulated: int
    stockout_weeks: int
    achieved_service_level: float
    avg_on_hand_units: float


def simulate(
    weekly_demand: np.ndarray,
    review_weeks: float,
    order_up_to_level: float,
    initial_on_hand: float | None = None,
) -> SimulationResult:
    """Runs one series through a periodic-review (R, S) policy.

    Every `review_weeks` weeks (rounded to the nearest whole week, minimum
    1), on-hand is topped up to `order_up_to_level`. Between reviews,
    on-hand is depleted by that week's observed demand; a week where
    demand exceeds on-hand is a stockout week and the shortfall is lost
    (no backorder -- docs/domains/inventory.md: "Negative on-hand is
    impossible in the warehouse").

    `initial_on_hand` defaults to `order_up_to_level`, i.e. the series
    starts in the steady state the policy targets -- avoids a cold-start
    ramp-up biasing the measured service level downward in a way that has
    nothing to do with the policy itself.
    """
    review_period = max(round(review_weeks), 1)
    on_hand = float(initial_on_hand if initial_on_hand is not None else order_up_to_level)
    stockout_weeks = 0
    n = len(weekly_demand)
    on_hand_trace = np.empty(n)

    for week in range(n):
        demand = float(weekly_demand[week])
        shortfall = demand - on_hand
        on_hand = max(on_hand - demand, 0.0)
        if shortfall > 0:
            stockout_weeks += 1
        if week % review_period == review_period - 1:
            on_hand = max(on_hand, order_up_to_level)
        on_hand_trace[week] = on_hand

    return SimulationResult(
        weeks_simulated=n,
        stockout_weeks=stockout_weeks,
        achieved_service_level=(1 - stockout_weeks / n) if n else float("nan"),
        avg_on_hand_units=float(on_hand_trace.mean()) if n else float("nan"),
    )
