"""Promotion scenario: category, promo_weeks (campaign length) -> margin
range and stockout-risk range during the promotional window.

Chain:
  1. mart_pricing.promotional_lift (EATP-020, Welch's t-test) -> incremental
     units per promotional line, with a 95% CI, and the measured uplift
     ratio (mean promotional-line quantity / mean non-promotional-line
     quantity).
  2. mart_pricing.promotion_scoring (EATP-020's standard promotional-ROI
     decomposition) -> the category's per-unit margins and its annual
     gross/pull-forward/net promotional margin, at the network's observed
     ~14% promotional-line share. This project prorates that annual figure
     to a shorter campaign window (`promo_weeks / 52`) rather than
     recomputing the decomposition from scratch -- documented as a
     limitation: it assumes the same weekly promotional intensity as the
     historical average, only compressed into `promo_weeks`.
  3. mart_inventory.replenishment_policy (EATP-019) -> a Monte Carlo
     periodic-review simulation of the *current* order-up-to level under
     the uplifted demand, for exactly `promo_weeks` weeks -- can the
     existing safety stock absorb the promotional spike.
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

WEEKS_PER_YEAR = 52
MONTE_CARLO_REPEATS = 20
MAX_SIMULATED_SERIES = 15
RNG_SEED = 20260101


def _promo_margin(
    n_promo_lines, incremental_units_per_line, baseline_units, unit_margin_normal, unit_margin_promo
):
    incremental_units = n_promo_lines * incremental_units_per_line
    gross = incremental_units * unit_margin_promo - baseline_units * (
        unit_margin_normal - unit_margin_promo
    )
    return gross


def _simulate_promo_window(
    policy_sample: pl.DataFrame, uplift_ratio: float, promo_weeks: int, rng: np.random.Generator
) -> float:
    levels = []
    for row in policy_sample.iter_rows(named=True):
        d_promo = row["weekly_demand_mean_units"] * uplift_ratio
        sigma_promo = row["weekly_demand_std_units"] * uplift_ratio
        order_up_to = row["reorder_point_units"]
        for _ in range(MONTE_CARLO_REPEATS):
            demand = rng.normal(d_promo, max(sigma_promo, 0.0), size=promo_weeks).clip(min=0)
            result = formulas.simulate_periodic_review(
                demand,
                review_weeks=row["protection_interval_weeks_mean"],
                order_up_to=order_up_to,
                initial_on_hand=order_up_to,
            )
            levels.append(result.achieved_service_level)
    return float(np.mean(levels)) if levels else float("nan")


def run(con, category: str, promo_weeks: float) -> ScenarioResult:
    promo_categories = data.list_promotion_categories(con)
    if category not in promo_categories:
        raise ValueError(
            f"{category!r} has no promotional_lift row. Usable categories: {promo_categories}."
        )
    promo_weeks = max(round(promo_weeks), 1)
    scenario_scale = promo_weeks / WEEKS_PER_YEAR

    lift = data.fetch_promotional_lift(con, category)
    scoring = data.fetch_promotion_scoring(con, category)

    n_promo_lines_scenario = lift["n_promo_lines"] * scenario_scale
    # mart_pricing.promotion_scoring does not expose baseline_units directly (EATP-020's
    # score_promotions() selects only its final columns) -- recomputed from its own documented
    # formula, baseline_units = n_promo_lines * mean_qty_nonpromo (src/promotion/scoring.py).
    baseline_units_scenario = n_promo_lines_scenario * lift["mean_qty_nonpromo"]
    pullforward_scenario = scoring["pullforward_cost_eur"] * scenario_scale

    incremental_by_branch = {
        "low": lift["ci_low"],
        "expected": lift["incremental_units_per_promo_line"],
        "high": lift["ci_high"],
    }
    net_margin = {}
    for branch, incremental in incremental_by_branch.items():
        gross = _promo_margin(
            n_promo_lines_scenario,
            incremental,
            baseline_units_scenario,
            scoring["unit_margin_normal"],
            scoring["unit_margin_promo"],
        )
        net_margin[branch] = gross - pullforward_scenario

    margin_low, margin_high = min(net_margin.values()), max(net_margin.values())
    kpis = [
        KPIImpact(
            name=f"Promotion margin impact ({promo_weeks}-week campaign)",
            dimension="financial",
            value=RangeValue(margin_low, net_margin["expected"], margin_high, "eur"),
            baseline=0.0,
            note=f"Prorated from the category's observed annual net promotional margin "
            f"(EUR {scoring['net_promo_margin_eur']:,.0f}/year at the network's ~14% promotional-line share) "
            f"to a {promo_weeks}-week window; assumes the same weekly promotional intensity.",
        )
    ]

    mean_qty_nonpromo = lift["mean_qty_nonpromo"]
    uplift_by_branch = {
        "low": 1 + incremental_by_branch["low"] / mean_qty_nonpromo,
        "expected": lift["estimated_uplift_ratio"],
        "high": 1 + incremental_by_branch["high"] / mean_qty_nonpromo,
    }

    limitations = [
        "Assumes the same weekly promotional-line share as the 5-year historical average, compressed into "
        "the chosen campaign length -- not an independently modeled campaign intensity."
    ]

    inventory_categories = data.list_inventory_categories(con)
    trace = [
        "mart_pricing.promotional_lift (EATP-020, Welch's t-test, 95% CI)",
        "mart_pricing.promotion_scoring (EATP-020, promotional-ROI decomposition)",
    ]
    if category in inventory_categories:
        policy = data.fetch_replenishment_policy(con, category)
        sample = policy.sort("weekly_demand_mean_units", descending=True).head(MAX_SIMULATED_SERIES)
        target_service_level = float(policy["service_level_target"].mean())
        rng = np.random.default_rng(RNG_SEED)
        achieved = {
            branch: _simulate_promo_window(sample, ratio, promo_weeks, rng)
            for branch, ratio in uplift_by_branch.items()
        }
        risk_low, risk_high = min(achieved.values()), max(achieved.values())
        kpis.append(
            KPIImpact(
                name="Service level during promotion window",
                dimension="risk",
                value=RangeValue(risk_low, achieved["expected"], risk_high, "pct"),
                baseline=target_service_level,
                note=f"Monte Carlo over the {MAX_SIMULATED_SERIES} highest-volume SKU-store series, current "
                f"safety stock held fixed -- measures whether today's policy absorbs the promotional spike.",
            )
        )
        trace.append("mart_inventory.replenishment_policy (EATP-019) + periodic-review Monte Carlo")
    else:
        limitations.append(
            f"{category} has no inventory chain: excluded from mart_inventory.replenishment_policy "
            "(cross-docked, no warehouse-held position)."
        )

    sensitivity = [
        SensitivityItem(
            assumption="Promotional lift (95% CI)",
            low_output_eur=margin_low,
            high_output_eur=margin_high,
            note=f"incremental units/promo line 95% CI: [{lift['ci_low']:.2f}, {lift['ci_high']:.2f}]. "
            f"p={lift['p_value']:.4f}.",
        )
    ]
    doubled = net_margin["expected"] * 2
    halved = net_margin["expected"] * 0.5
    sensitivity.append(
        SensitivityItem(
            assumption="Campaign length (half vs. double)",
            low_output_eur=min(doubled, halved),
            high_output_eur=max(doubled, halved),
            note=f"Same weekly intensity, {promo_weeks // 2 or 1} vs. {promo_weeks * 2} weeks.",
        )
    )

    confidence_level, confidence_reason = formulas.confidence_from_significance(
        lift["p_value"], True
    )

    if margin_low > 0:
        recommendation = (
            f"Recommended: net promotional margin is positive across the full uncertainty range "
            f"(EUR {margin_low:,.0f} to EUR {margin_high:,.0f})."
        )
    elif margin_high < 0:
        recommendation = (
            f"Not recommended: net promotional margin is negative across the full uncertainty range "
            f"(EUR {margin_low:,.0f} to EUR {margin_high:,.0f}) -- {category} is flagged "
            f"{'underperforming' if scoring['is_underperforming'] else 'marginal'} at its historical intensity."
        )
    else:
        recommendation = (
            f"Uncertain: the estimated net promotional margin (EUR {margin_low:,.0f} to EUR {margin_high:,.0f}) "
            "straddles zero."
        )

    return ScenarioResult(
        scenario_type="promotion",
        category=category,
        lever={"promo_weeks": promo_weeks},
        kpis=kpis,
        sensitivity=sensitivity,
        confidence=ConfidenceAssessment(confidence_level, confidence_reason),
        trace=trace,
        recommendation=recommendation,
        limitations=limitations,
        chart=ChartSeries(
            "range_bar",
            {
                # EUR-denominated KPIs only -- a pct-unit KPI (e.g. achieved service level,
                # ~0-1) would be invisible on the same axis as a EUR-thousands range.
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
