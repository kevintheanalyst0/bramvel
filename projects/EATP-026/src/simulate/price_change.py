"""Price-change scenario: category, price_change_pct -> margin range,
inventory-value range, and unadjusted-policy stockout-risk range.

Chain:
  1. mart_pricing.elasticity_by_category (EATP-020, log-log OLS with HC1
     robust CI) -> beta_price point estimate + 95% CI.
  2. mart_pricing.margin_simulation's price_change_pct=0 row -> the
     category's real (P0, Q0, cost) baseline, never invented.
  3. formulas.margin_at_price_change, evaluated at beta_point/ci_low/ci_high
     -> a margin range at the requested price change (constant-elasticity
     demand response, EATP-020's own functional form).
  4. mart_inventory.replenishment_policy (EATP-019, King's formula) ->
     weekly demand mean/std scaled by the same quantity ratio the elasticity
     step implies, safety stock and order-up-to level recomputed per
     SKU-store row, and Monte Carlo periodic-review simulation of the
     *current, unadjusted* policy under the shifted demand -- the
     transitional risk of a price change before inventory is re-tuned.

Categories outside mart_pricing.margin_simulation (positive or
statistically-indistinguishable-from-zero elasticity) are out of scope --
same decision EATP-020's own README documents. Fresh Food has no inventory
chain (mart_inventory.replenishment_policy excludes it -- cross-docked, no
warehouse-held position).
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

DEMAND_STD_STRESS_FACTORS = (0.5, 1.5)  # a plausible "less volatile" / "more volatile" bracket
MONTE_CARLO_REPEATS = 20
SIMULATION_WEEKS = 52
MAX_SIMULATED_SERIES = 15  # highest-volume SKU-store rows, for a representative-but-fast simulation
RNG_SEED = 20260101  # docs/business/parameters.md's HISTORY_END, reused as a stable seed


def _margin_range(price_change_pct, betas, price_eur, quantity, unit_cost_eur):
    margins = [
        formulas.margin_at_price_change(price_change_pct, b, price_eur, quantity, unit_cost_eur)[2]
        for b in betas
    ]
    return min(margins), max(margins)


def _simulate_transitional_risk(
    policy_sample: pl.DataFrame, ratio: float, rng: np.random.Generator
) -> float:
    """Achieved service level of the *current* order-up-to level (not
    re-tuned) once weekly demand shifts by `ratio` -- averaged over
    `MAX_SIMULATED_SERIES` representative SKU-store rows and
    `MONTE_CARLO_REPEATS` synthetic 52-week demand draws each."""
    levels = []
    for row in policy_sample.iter_rows(named=True):
        d_new = row["weekly_demand_mean_units"] * ratio
        sigma_d_new = row["weekly_demand_std_units"] * ratio
        current_order_up_to = row["reorder_point_units"]  # == order-up-to, periodic review
        for _ in range(MONTE_CARLO_REPEATS):
            demand = rng.normal(d_new, max(sigma_d_new, 0.0), size=SIMULATION_WEEKS).clip(min=0)
            result = formulas.simulate_periodic_review(
                demand,
                review_weeks=row["protection_interval_weeks_mean"],
                order_up_to=current_order_up_to,
                initial_on_hand=current_order_up_to,
            )
            levels.append(result.achieved_service_level)
    return float(np.mean(levels)) if levels else float("nan")


def run(con, category: str, price_change_pct: float) -> ScenarioResult:
    price_categories = data.list_price_change_categories(con)
    if category not in price_categories:
        raise ValueError(
            f"{category!r} has no statistically usable price elasticity at this warehouse "
            f"(mart_pricing.margin_simulation only simulates categories with a negative "
            f"point-estimate beta_price). Usable categories: {price_categories}."
        )

    elasticity = (
        data.fetch_elasticity_by_category(con)
        .filter(pl.col("category") == category)
        .row(0, named=True)
    )
    curve = data.fetch_margin_simulation(con, category)
    baseline = curve.filter(pl.col("price_change_pct") == 0).row(0, named=True)
    price_eur, quantity0, margin0 = (
        baseline["price_eur"],
        baseline["quantity"],
        baseline["margin_eur"],
    )
    unit_cost_eur = price_eur - margin0 / quantity0

    betas = {
        "low": elasticity["ci_low"],
        "expected": elasticity["beta_price"],
        "high": elasticity["ci_high"],
    }
    margins = {
        k: formulas.margin_at_price_change(
            price_change_pct, b, price_eur, quantity0, unit_cost_eur
        )[2]
        for k, b in betas.items()
    }
    margin_change = {k: v - margin0 for k, v in margins.items()}
    margin_low, margin_high = min(margin_change.values()), max(margin_change.values())

    kpis = [
        KPIImpact(
            name="Margin impact vs. current price",
            dimension="financial",
            value=RangeValue(margin_low, margin_change["expected"], margin_high, "eur"),
            baseline=0.0,
            note=f"At dev scale (docs/business/parameters.md's scaling rule); category baseline margin is "
            f"EUR {margin0:,.0f}/year.",
        )
    ]

    # Full swept curve for the chart, same three betas across every step already computed by
    # mart_pricing.margin_simulation for beta_expected -- recomputed here for ci_low/ci_high too.
    steps = sorted(curve["price_change_pct"].unique().to_list())
    curve_low, curve_expected, curve_high = [], [], []
    for step in steps:
        row = curve.filter(pl.col("price_change_pct") == step).row(0, named=True)
        curve_expected.append(row["margin_eur"])
        lo, hi = _margin_range(
            step, [betas["low"], betas["high"]], price_eur, quantity0, unit_cost_eur
        )
        curve_low.append(lo)
        curve_high.append(hi)

    sensitivity = [
        SensitivityItem(
            assumption="Price elasticity (95% CI)",
            low_output_eur=margin_change["low"],
            high_output_eur=margin_change["high"],
            note=f"beta_price 95% CI: [{betas['low']:.3f}, {betas['high']:.3f}]. n_obs={elasticity['n_obs']}, "
            f"r_squared={elasticity['r_squared']:.2f}.",
        )
    ]

    limitations = [
        "Only categories with a statistically negative point-estimate elasticity are simulated "
        "(mart_pricing.margin_simulation's own scope)."
    ]

    inventory_categories = data.list_inventory_categories(con)
    if category in inventory_categories:
        policy = data.fetch_replenishment_policy(con, category)
        current_ss_value = float(policy["safety_stock_value_eur"].sum())

        ratios = {
            k: formulas.constant_elasticity_quantity_ratio(price_change_pct, b)
            for k, b in betas.items()
        }
        ss_value_delta = {}
        for k, ratio in ratios.items():
            scaled = policy.with_columns(
                (pl.col("weekly_demand_mean_units") * ratio).alias("d_new"),
                (pl.col("weekly_demand_std_units") * ratio).alias("sigma_d_new"),
            )
            ss_new = scaled.select(
                pl.struct(
                    [
                        "d_new",
                        "sigma_d_new",
                        "protection_interval_weeks_mean",
                        "protection_interval_weeks_std",
                        "service_level_z",
                    ]
                )
                .map_elements(
                    lambda r: formulas.kings_safety_stock(
                        r["d_new"],
                        r["sigma_d_new"],
                        r["protection_interval_weeks_mean"],
                        r["protection_interval_weeks_std"],
                        r["service_level_z"],
                    ),
                    return_dtype=pl.Float64,
                )
                .alias("ss_new")
            )["ss_new"]
            ss_value_new = float((ss_new * policy["standard_cost_eur"]).sum())
            ss_value_delta[k] = ss_value_new - current_ss_value

        inv_low, inv_high = min(ss_value_delta.values()), max(ss_value_delta.values())
        kpis.append(
            KPIImpact(
                name="Inventory value change (safety stock)",
                dimension="operational",
                value=RangeValue(inv_low, ss_value_delta["expected"], inv_high, "eur"),
                baseline=current_ss_value,
                note="Demand volatility (std) assumed to scale with the same ratio as the mean, i.e. "
                "constant coefficient of variation, when price shifts demand.",
            )
        )

        sample = policy.sort("weekly_demand_mean_units", descending=True).head(MAX_SIMULATED_SERIES)
        target_service_level = float(policy["service_level_target"].mean())
        rng = np.random.default_rng(RNG_SEED)
        achieved = {
            k: _simulate_transitional_risk(sample, ratio, rng) for k, ratio in ratios.items()
        }
        risk_low, risk_high = min(achieved.values()), max(achieved.values())
        kpis.append(
            KPIImpact(
                name="Service level during transition (policy not yet re-tuned)",
                dimension="risk",
                value=RangeValue(risk_low, achieved["expected"], risk_high, "pct"),
                baseline=target_service_level,
                note=f"Monte Carlo over the {MAX_SIMULATED_SERIES} highest-volume SKU-store series in "
                f"{category}, {MONTE_CARLO_REPEATS} draws each, current order-up-to level held fixed.",
            )
        )

        sigma_lo, sigma_hi = DEMAND_STD_STRESS_FACTORS
        stressed = []
        for factor in (sigma_lo, sigma_hi):
            scaled = policy.with_columns(
                (pl.col("weekly_demand_std_units") * factor).alias("sigma_d_stress")
            )
            ss_stress = scaled.select(
                pl.struct(
                    [
                        "weekly_demand_mean_units",
                        "sigma_d_stress",
                        "protection_interval_weeks_mean",
                        "protection_interval_weeks_std",
                        "service_level_z",
                    ]
                )
                .map_elements(
                    lambda r: formulas.kings_safety_stock(
                        r["weekly_demand_mean_units"],
                        r["sigma_d_stress"],
                        r["protection_interval_weeks_mean"],
                        r["protection_interval_weeks_std"],
                        r["service_level_z"],
                    ),
                    return_dtype=pl.Float64,
                )
                .alias("ss")
            )["ss"]
            stressed.append(
                float((ss_stress * policy["standard_cost_eur"]).sum()) - current_ss_value
            )
        sensitivity.append(
            SensitivityItem(
                assumption="Demand volatility (+/-50% of measured weekly std)",
                low_output_eur=min(stressed),
                high_output_eur=max(stressed),
                note="Stress-tests EATP-017's own calibrated demand std, holding the mean fixed.",
            )
        )
    else:
        limitations.append(
            f"{category} has no inventory chain: excluded from mart_inventory.replenishment_policy "
            "(cross-docked, no warehouse-held position)."
        )

    confidence_level, confidence_reason = formulas.confidence_from_significance(
        elasticity["p_value"], elasticity["is_plausible"]
    )

    if margin_low > 0:
        recommendation = (
            f"Recommended: margin impact is positive across the full uncertainty range "
            f"(EUR {margin_low:,.0f} to EUR {margin_high:,.0f})."
        )
    elif margin_high < 0:
        recommendation = (
            f"Not recommended: margin impact is negative across the full uncertainty range "
            f"(EUR {margin_low:,.0f} to EUR {margin_high:,.0f})."
        )
    else:
        recommendation = (
            f"Uncertain: the estimated margin impact (EUR {margin_low:,.0f} to EUR {margin_high:,.0f}) "
            "straddles zero. Consider a small-scale test before a full rollout."
        )

    return ScenarioResult(
        scenario_type="price_change",
        category=category,
        lever={"price_change_pct": price_change_pct},
        kpis=kpis,
        sensitivity=sensitivity,
        confidence=ConfidenceAssessment(confidence_level, confidence_reason),
        trace=[
            t
            for t in [
                "mart_pricing.elasticity_by_category (EATP-020, log-log OLS, HC1 robust CI)",
                "mart_pricing.margin_simulation baseline (EATP-020, constant-elasticity demand response)",
                "mart_inventory.replenishment_policy (EATP-019, King's formula safety stock)"
                if category in inventory_categories
                else "",
                "EATP-019 periodic-review (R,S) simulation, Monte Carlo"
                if category in inventory_categories
                else "",
            ]
            if t
        ],
        recommendation=recommendation,
        limitations=limitations,
        chart=ChartSeries(
            "range_curve",
            {
                "categories": [f"{s:+d}%" for s in steps],
                "expected": [round(v, 2) for v in curve_expected],
                "low": [round(v, 2) for v in curve_low],
                "high": [round(v, 2) for v in curve_high],
                "unit": "eur",
                "zero_index": steps.index(0),
            },
        ),
    )
