"""Assortment-change scenario: category, n_skus_removed -> revenue/margin
at risk and freed inventory value, each as an honest 0%-recapture /
100%-recapture range -- no substitution-recapture rate exists anywhere in
docs/business/parameters.md or docs/catalogs/, and hard rule 5 forbids
inventing one. mart_pricing.cannibalization_pairs measures a *cross-product*
effect for a small sample of substitute pairs at r_squared ~0.2-0.3, mostly
statistically insignificant (see that mart's own generation, EATP-020's
promotion/cannibalization.py) -- too noisy to anchor a specific recapture
rate on, so it is surfaced only as context, never as the range's midpoint.

Chain:
  1. core.fact_sales_line / dim_product -> the category's SKUs ranked
     ascending by the most recent full year's net sales revenue; the bottom
     `n_skus_removed` are the ones a rationalisation would discontinue
     first.
  2. mart_inventory.replenishment_policy (EATP-019) -> the removed SKUs'
     own reorder-point value (0% recapture: fully freed) vs. the *net* of
     that against the extra safety stock the remaining category SKUs would
     need if 100% of the lost demand transferred to them (same demand-ratio
     King's-formula recompute as price_change.py's inventory chain).
"""

from __future__ import annotations

import polars as pl

from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS

from . import data, formulas
from .types import (
    ChartSeries,
    ConfidenceAssessment,
    KPIImpact,
    RangeValue,
    ScenarioResult,
    SensitivityItem,
)


def _reorder_point_value(policy: pl.DataFrame, demand_col: str, std_col: str) -> float:
    values = policy.select(
        pl.struct(
            [
                demand_col,
                std_col,
                "protection_interval_weeks_mean",
                "protection_interval_weeks_std",
                "service_level_z",
                "standard_cost_eur",
            ]
        )
        .map_elements(
            lambda r: (
                formulas.order_up_to_level(
                    r[demand_col],
                    r["protection_interval_weeks_mean"],
                    formulas.kings_safety_stock(
                        r[demand_col],
                        r[std_col],
                        r["protection_interval_weeks_mean"],
                        r["protection_interval_weeks_std"],
                        r["service_level_z"],
                    ),
                )
                * r["standard_cost_eur"]
            ),
            return_dtype=pl.Float64,
        )
        .alias("value")
    )["value"]
    return float(values.sum())


def run(con, category: str, n_skus_removed: float) -> ScenarioResult:
    year = CURRENT_DATE_FOR_ANALYSIS.year
    ranking = data.fetch_sku_revenue_ranking(con, category, year)
    if ranking.is_empty():
        raise ValueError(f"No SKUs with a {year} sale in category={category!r}.")
    n_skus_removed = min(max(round(n_skus_removed), 1), ranking.height)

    removed = ranking.head(n_skus_removed)
    revenue_at_risk = float(removed["net_sales_amount_eur"].sum())
    margin_at_risk = float(removed["gross_profit_eur"].sum())
    units_at_risk = float(removed["units_sold"].sum())

    kpis = [
        KPIImpact(
            name=f"Revenue at risk ({n_skus_removed} lowest-revenue SKUs, {year})",
            dimension="financial",
            value=RangeValue(-revenue_at_risk, -revenue_at_risk / 2, 0.0, "eur"),
            baseline=0.0,
            note="0% = fully recaptured by remaining category SKUs; -100% = fully lost. 'Expected' is the "
            "midpoint of that range, not a model estimate -- no substitution-recapture rate exists in "
            "docs/business/parameters.md to justify a specific point (hard rule 5).",
        ),
        KPIImpact(
            name=f"Gross profit at risk ({n_skus_removed} lowest-revenue SKUs, {year})",
            dimension="financial",
            value=RangeValue(-margin_at_risk, -margin_at_risk / 2, 0.0, "eur"),
            baseline=0.0,
            note="Same 0%/100% recapture convention as revenue at risk.",
        ),
    ]

    limitations = [
        "No cross-SKU substitution-recapture rate exists in this warehouse's parameters -- revenue and "
        "margin at risk are presented as the honest [0% recaptured, 100% recaptured] bounds, not a single "
        "estimate.",
    ]

    inventory_categories = data.list_inventory_categories(con)
    trace = [
        "core.fact_sales_line / core.dim_product (bottom-N-by-revenue ranking)",
    ]
    if category in inventory_categories:
        policy = data.fetch_replenishment_policy(con, category)
        removed_keys = set(removed["product_key"].to_list())
        removed_policy = policy.filter(pl.col("product_key").is_in(removed_keys))
        remaining_policy = policy.filter(~pl.col("product_key").is_in(removed_keys))

        freed_zero_recapture = float(removed_policy["reorder_point_value_eur"].sum())

        if remaining_policy.is_empty() or remaining_policy["weekly_demand_mean_units"].sum() == 0:
            freed_full_recapture = freed_zero_recapture
        else:
            removed_weekly_demand = float(removed_policy["weekly_demand_mean_units"].sum())
            remaining_weekly_demand = float(remaining_policy["weekly_demand_mean_units"].sum())
            transfer_ratio = 1 + removed_weekly_demand / remaining_weekly_demand
            remaining_current = float(remaining_policy["reorder_point_value_eur"].sum())
            remaining_scaled = remaining_policy.with_columns(
                (pl.col("weekly_demand_mean_units") * transfer_ratio).alias("d_new"),
                (pl.col("weekly_demand_std_units") * transfer_ratio).alias("sigma_new"),
            )
            remaining_new = _reorder_point_value(remaining_scaled, "d_new", "sigma_new")
            recapture_cost = remaining_new - remaining_current
            freed_full_recapture = freed_zero_recapture - recapture_cost

        freed_low = min(freed_zero_recapture, freed_full_recapture)
        freed_high = max(freed_zero_recapture, freed_full_recapture)
        kpis.append(
            KPIImpact(
                name="Freed inventory capital (reorder-point value)",
                dimension="operational",
                value=RangeValue(freed_low, (freed_low + freed_high) / 2, freed_high, "eur"),
                baseline=0.0,
                note="Low end: 100% of the lost demand transfers to remaining category SKUs, which need "
                "more safety stock in turn, netting against the freed amount. High end: 0% transfers, "
                "fully freed.",
            )
        )
        trace.append(
            "mart_inventory.replenishment_policy (EATP-019, King's formula, transfer-ratio recompute)"
        )
    else:
        limitations.append(
            f"{category} has no inventory chain: excluded from mart_inventory.replenishment_policy "
            "(cross-docked, no warehouse-held position)."
        )

    sensitivity = [
        SensitivityItem(
            assumption="Substitution recapture (0% vs. 100%)",
            low_output_eur=-revenue_at_risk,
            high_output_eur=0.0,
            note="The dominant, structurally unresolved assumption in this scenario.",
        ),
        SensitivityItem(
            assumption="Number of SKUs removed (+/-25%)",
            low_output_eur=-float(
                ranking.head(max(round(n_skus_removed * 0.75), 1))["net_sales_amount_eur"].sum()
            ),
            high_output_eur=-float(
                ranking.head(round(n_skus_removed * 1.25))["net_sales_amount_eur"].sum()
            ),
            note=f"{max(round(n_skus_removed * 0.75), 1)} vs {round(n_skus_removed * 1.25)} SKUs instead of {n_skus_removed}.",
        ),
    ]

    cannibalization = con.execute(
        "select count(*) from mart_pricing.cannibalization_pairs where category = ? and p_value < 0.05",
        [category],
    ).fetchone()[0]
    if cannibalization:
        limitations.append(
            f"mart_pricing.cannibalization_pairs shows {cannibalization} statistically significant "
            f"substitute-pair effect(s) in {category} -- directional context only, not precise enough to "
            "narrow the recapture range above."
        )

    confidence_level, confidence_reason = (
        "Low",
        "The financial range is bounded, not estimated -- no data exists to place a point within it, so "
        "confidence reflects the ranking's own reliability (one year of real sales), not the recapture rate.",
    )

    recommendation = (
        f"Removing the {n_skus_removed} lowest-revenue SKUs in {category} puts EUR {revenue_at_risk:,.0f} of "
        f"{year} revenue (EUR {margin_at_risk:,.0f} gross profit, {units_at_risk:,.0f} units) at risk, "
        f"bounded by how much of that demand the remaining assortment recaptures -- unresolved at this "
        f"warehouse. Treat as a candidate list for manual review, not an automatic delisting."
    )

    return ScenarioResult(
        scenario_type="assortment",
        category=category,
        lever={"n_skus_removed": n_skus_removed, "year": year},
        kpis=kpis,
        sensitivity=sensitivity,
        confidence=ConfidenceAssessment(confidence_level, confidence_reason),
        trace=trace,
        recommendation=recommendation,
        limitations=limitations,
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
