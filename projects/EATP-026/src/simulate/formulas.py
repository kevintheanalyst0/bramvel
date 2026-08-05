"""Shared math primitives this project's scenario chains compose.

Each function re-implements a formula that an upstream project (EATP-019 or
EATP-020) already established and documented -- never a new one. Reimplemented
locally rather than imported cross-project because `roadmap/charters/`'s
"Self-contained" convention (see repository map in the project rules) keeps each
project's own `src/` free of a dependency on another project's internal
module layout; the *data* contract between projects is the mart (`mart_pricing.*`,
`mart_inventory.replenishment_policy`), not their Python packages. Every
formula here cites its source so a change upstream can be reconciled by eye.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def constant_elasticity_quantity_ratio(price_change_pct: float, beta_price: float) -> float:
    """Q1 / Q0 for a price change, under the constant-elasticity demand
    model `Q1 = Q0 * (P1/P0)^beta` -- projects/EATP-020/src/elasticity/
    simulate.py's `simulate_margin_curve`."""
    return (1 + price_change_pct / 100.0) ** beta_price


def margin_at_price_change(
    price_change_pct: float,
    beta_price: float,
    price_eur: float,
    quantity: float,
    unit_cost_eur: float,
) -> tuple[float, float, float]:
    """(new_price, new_quantity, new_margin_eur) at one swept price-change
    step -- same per-step formula as EATP-020's `simulate_margin_curve`,
    evaluated at an arbitrary `price_change_pct` rather than only its fixed
    +/-20%, 2-point-percent grid."""
    ratio = constant_elasticity_quantity_ratio(price_change_pct, beta_price)
    new_price = price_eur * (1 + price_change_pct / 100.0)
    new_quantity = quantity * ratio
    new_margin = (new_price - unit_cost_eur) * new_quantity
    return new_price, new_quantity, new_margin


def kings_safety_stock(
    weekly_demand_mean: float,
    weekly_demand_std: float,
    protection_interval_weeks_mean: float,
    protection_interval_weeks_std: float,
    service_level_z: float,
) -> float:
    """SS = Z * sqrt(L * sigma_d^2 + d^2 * sigma_L^2) -- King's formula for
    safety stock under joint demand and protection-interval uncertainty,
    projects/EATP-019/src/policy/formula.py."""
    variance = (
        protection_interval_weeks_mean * weekly_demand_std**2
        + weekly_demand_mean**2 * protection_interval_weeks_std**2
    )
    return float(service_level_z * np.sqrt(max(variance, 0.0)))


def order_up_to_level(
    weekly_demand_mean: float,
    protection_interval_weeks_mean: float,
    safety_stock: float,
) -> float:
    """Order-up-to level = expected demand over the protection interval plus
    the safety buffer -- projects/EATP-019/src/policy/formula.py. Under a
    periodic-review policy this equals the reorder point (see that module's
    docstring)."""
    return weekly_demand_mean * protection_interval_weeks_mean + safety_stock


@dataclass(frozen=True)
class SimulationResult:
    weeks_simulated: int
    stockout_weeks: int
    achieved_service_level: float
    avg_on_hand_units: float


def simulate_periodic_review(
    weekly_demand: np.ndarray,
    review_weeks: float,
    order_up_to: float,
    initial_on_hand: float | None = None,
) -> SimulationResult:
    """Periodic-review (R, S) stockout simulation -- projects/EATP-019/src/
    simulation/engine.py's `simulate`, reimplemented verbatim (see that
    module's docstring for the full derivation and its documented
    limitations, which apply here unchanged)."""
    review_period = max(round(review_weeks), 1)
    on_hand = float(initial_on_hand if initial_on_hand is not None else order_up_to)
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
            on_hand = max(on_hand, order_up_to)
        on_hand_trace[week] = on_hand

    return SimulationResult(
        weeks_simulated=n,
        stockout_weeks=stockout_weeks,
        achieved_service_level=(1 - stockout_weeks / n) if n else float("nan"),
        avg_on_hand_units=float(on_hand_trace.mean()) if n else float("nan"),
    )


def z_for_service_level(service_level: float) -> float:
    """Standard normal quantile for a target cycle service level --
    projects/EATP-019/src/policy/service_level.py."""
    from scipy.stats import norm

    return float(norm.ppf(service_level))


def confidence_from_significance(p_value: float, is_plausible: bool = True) -> tuple[str, str]:
    """(level, reason) from an upstream regression's own diagnostics --
    no new confidence metric invented, just a plain-language reading of
    the p-value/plausibility EATP-020's elasticity.model and promotion.lift
    already compute. Standard significance conventions (p<0.01, p<0.05),
    same thresholds EATP-020's own promotion/scoring.py uses for pull-forward
    significance."""
    if not is_plausible:
        return (
            "Low",
            "The underlying estimate falls outside the plausible range and should be treated as noise, not signal.",
        )
    if p_value < 0.01:
        return (
            "High",
            f"The underlying estimate is highly statistically significant (p={p_value:.3f}).",
        )
    if p_value < 0.05:
        return (
            "Medium",
            f"The underlying estimate is statistically significant (p={p_value:.3f}) but the confidence interval is still wide.",
        )
    return (
        "Low",
        f"The underlying estimate is not statistically significant (p={p_value:.3f}) -- treat the point estimate as indicative only.",
    )
