"""Service-level scenario: category, new_service_level_target -> inventory
value range and achieved-service-level range, before vs. after.

Chain:
  1. mart_inventory.replenishment_policy (EATP-019) -> each SKU-store row's
     current weekly demand mean/std, protection interval mean/std, and
     safety stock/order-up-to level under its current ABC-class target.
  2. formulas.z_for_service_level + formulas.kings_safety_stock (EATP-019's
     own formulas) -> safety stock and order-up-to level recomputed at the
     new target, applied uniformly across every SKU-store row in the
     category (overriding each row's current ABC-based target) -- a
     category-wide override, documented as a simplification; the charter's
     "service level target" lever does not specify ABC-class granularity.
  3. formulas.simulate_periodic_review, Monte Carlo -> achieved service
     level under the old vs. the new order-up-to level, over the same
     synthetic demand draws either way (paired comparison).
"""

from __future__ import annotations

import numpy as np
import polars as pl

from . import data, formulas
from .types import (
    ChartSeries,
    ConfidenceAssessment,
    KPIImpact,
    RangeValue,
    ScenarioResult,
    SensitivityItem,
)

MONTE_CARLO_REPEATS = 20
SIMULATION_WEEKS = 52
MAX_SIMULATED_SERIES = 15
RNG_SEED = 20260101
DEMAND_STD_STRESS_FACTORS = (0.5, 1.5)
TARGET_SENSITIVITY_DELTA = 0.02


def _safety_stock_value(
    policy: pl.DataFrame,
    z: float,
    demand_col: str = "weekly_demand_mean_units",
    std_col: str = "weekly_demand_std_units",
) -> float:
    ss = policy.select(
        pl.struct(
            [demand_col, std_col, "protection_interval_weeks_mean", "protection_interval_weeks_std"]
        )
        .map_elements(
            lambda r: formulas.kings_safety_stock(
                r[demand_col],
                r[std_col],
                r["protection_interval_weeks_mean"],
                r["protection_interval_weeks_std"],
                z,
            ),
            return_dtype=pl.Float64,
        )
        .alias("ss")
    )["ss"]
    return float((ss * policy["standard_cost_eur"]).sum())


def _paired_service_levels(
    policy_sample: pl.DataFrame, new_z: float, rng: np.random.Generator
) -> tuple[list[float], list[float]]:
    old_levels, new_levels = [], []
    for row in policy_sample.iter_rows(named=True):
        d, sigma_d = row["weekly_demand_mean_units"], row["weekly_demand_std_units"]
        interval_mean = row["protection_interval_weeks_mean"]
        interval_std = row["protection_interval_weeks_std"]
        old_order_up_to = row["reorder_point_units"]
        new_ss = formulas.kings_safety_stock(d, sigma_d, interval_mean, interval_std, new_z)
        new_order_up_to = formulas.order_up_to_level(d, interval_mean, new_ss)
        for _ in range(MONTE_CARLO_REPEATS):
            demand = rng.normal(d, max(sigma_d, 0.0), size=SIMULATION_WEEKS).clip(min=0)
            old_result = formulas.simulate_periodic_review(
                demand, interval_mean, old_order_up_to, old_order_up_to
            )
            new_result = formulas.simulate_periodic_review(
                demand, interval_mean, new_order_up_to, new_order_up_to
            )
            old_levels.append(old_result.achieved_service_level)
            new_levels.append(new_result.achieved_service_level)
    return old_levels, new_levels


def run(con, category: str, new_service_level: float) -> ScenarioResult:
    inventory_categories = data.list_inventory_categories(con)
    if category not in inventory_categories:
        raise ValueError(
            f"{category!r} has no mart_inventory.replenishment_policy row (cross-docked categories are "
            f"excluded). Usable categories: {inventory_categories}."
        )
    if not (0.5 < new_service_level < 0.999):
        raise ValueError("new_service_level must be between 0.5 and 0.999.")

    policy = data.fetch_replenishment_policy(con, category)
    current_ss_value = float(policy["safety_stock_value_eur"].sum())
    current_target = float(policy["service_level_target"].mean())

    new_z = formulas.z_for_service_level(new_service_level)

    branches = {
        "low": policy.with_columns(
            (pl.col("weekly_demand_mean_units") - pl.col("weekly_demand_std_units"))
            .clip(lower_bound=0)
            .alias("d_branch")
        ),
        "expected": policy.with_columns(pl.col("weekly_demand_mean_units").alias("d_branch")),
        "high": policy.with_columns(
            (pl.col("weekly_demand_mean_units") + pl.col("weekly_demand_std_units")).alias(
                "d_branch"
            )
        ),
    }
    ss_value_new = {
        k: _safety_stock_value(df, new_z, demand_col="d_branch", std_col="weekly_demand_std_units")
        for k, df in branches.items()
    }
    ss_delta = {k: v - current_ss_value for k, v in ss_value_new.items()}
    delta_low, delta_high = min(ss_delta.values()), max(ss_delta.values())

    kpis = [
        KPIImpact(
            name=f"Inventory value change (target {current_target:.0%} -> {new_service_level:.0%})",
            dimension="operational",
            value=RangeValue(delta_low, ss_delta["expected"], delta_high, "eur"),
            baseline=current_ss_value,
            note="Low/high evaluated at the weekly demand mean +/- one measured standard deviation "
            "(EATP-017's own calibrated dispersion), new_z held fixed.",
        )
    ]

    sample = policy.sort("weekly_demand_mean_units", descending=True).head(MAX_SIMULATED_SERIES)
    rng = np.random.default_rng(RNG_SEED)
    old_levels, new_levels = _paired_service_levels(sample, new_z, rng)
    old_achieved = float(np.mean(old_levels))
    new_low, new_expected, new_high = (
        float(np.percentile(new_levels, 10)),
        float(np.mean(new_levels)),
        float(np.percentile(new_levels, 90)),
    )
    kpis.append(
        KPIImpact(
            name="Achieved service level (simulated)",
            dimension="risk",
            value=RangeValue(new_low, new_expected, new_high, "pct"),
            baseline=old_achieved,
            note=f"10th/90th percentile across {MONTE_CARLO_REPEATS} Monte Carlo draws over the "
            f"{MAX_SIMULATED_SERIES} highest-volume SKU-store series; baseline is the current policy's own "
            f"simulated achieved level, not its {current_target:.0%} target.",
        )
    )

    sigma_lo, sigma_hi = DEMAND_STD_STRESS_FACTORS
    stressed = []
    for factor in (sigma_lo, sigma_hi):
        scaled = policy.with_columns(
            (pl.col("weekly_demand_std_units") * factor).alias("sigma_stress")
        )
        stressed.append(
            _safety_stock_value(scaled, new_z, std_col="sigma_stress") - current_ss_value
        )

    target_lo = max(new_service_level - TARGET_SENSITIVITY_DELTA, 0.5)
    target_hi = min(new_service_level + TARGET_SENSITIVITY_DELTA, 0.995)
    target_swing = [
        _safety_stock_value(policy, formulas.z_for_service_level(t)) - current_ss_value
        for t in (target_lo, target_hi)
    ]

    sensitivity = [
        SensitivityItem(
            assumption=f"Target itself (+/-{TARGET_SENSITIVITY_DELTA:.0%})",
            low_output_eur=min(target_swing),
            high_output_eur=max(target_swing),
            note=f"{target_lo:.1%} vs {target_hi:.1%} instead of the requested {new_service_level:.1%}.",
        ),
        SensitivityItem(
            assumption="Demand volatility (+/-50% of measured weekly std)",
            low_output_eur=min(stressed),
            high_output_eur=max(stressed),
            note="Stress-tests EATP-017's own calibrated demand std, holding the mean fixed.",
        ),
    ]

    if 0.90 <= new_service_level <= 0.99:
        confidence_level, confidence_reason = (
            "High",
            (
                "The requested target sits within the range already validated by EATP-019's own ABC-class "
                "targets (90-98%)."
            ),
        )
    elif 0.80 <= new_service_level < 0.90 or 0.99 < new_service_level <= 0.995:
        confidence_level, confidence_reason = (
            "Medium",
            (
                "The requested target is outside EATP-019's validated 90-98% range; King's formula still "
                "applies but the normal-demand approximation is less tested this far out."
            ),
        )
    else:
        confidence_level, confidence_reason = (
            "Low",
            (
                "The requested target is well outside any range this warehouse's policy has been validated "
                "against -- treat the output as a rough extrapolation."
            ),
        )

    direction = "Raising" if new_service_level > current_target else "Lowering"
    cost_verb = "costs" if ss_delta["expected"] >= 0 else "frees up"
    recommendation = (
        f"{direction} the target to {new_service_level:.0%} {cost_verb} EUR {abs(ss_delta['expected']):,.0f} "
        f"in safety stock (range EUR {delta_low:,.0f} to EUR {delta_high:,.0f}) and moves simulated "
        f"achieved service level from {old_achieved:.1%} to {new_expected:.1%} (range {new_low:.1%}-{new_high:.1%})."
    )

    return ScenarioResult(
        scenario_type="service_level",
        category=category,
        lever={"new_service_level": new_service_level, "current_target": current_target},
        kpis=kpis,
        sensitivity=sensitivity,
        confidence=ConfidenceAssessment(confidence_level, confidence_reason),
        trace=[
            "mart_inventory.replenishment_policy (EATP-019)",
            "King's formula safety stock, recomputed at the new target (EATP-019's policy/formula.py)",
            "EATP-019 periodic-review (R,S) simulation, paired Monte Carlo",
        ],
        recommendation=recommendation,
        limitations=[
            "Applies the new target uniformly across the whole category, overriding each SKU-store's "
            "current ABC-class-based target."
        ],
        chart=ChartSeries(
            "range_bar",
            {
                "items": [
                    {
                        "label": k.name,
                        "low": k.value.low,
                        "expected": k.value.expected,
                        "high": k.value.high,
                        "unit": k.value.unit,
                    }
                    for k in kpis
                    if k.value.unit == "eur"
                ]
            },
        ),
    )
