"""Unit tests for src/elasticity/simulate.py -- pure polars, no warehouse
needed."""

from __future__ import annotations

import polars as pl
from eatp020_src.elasticity import simulate


def test_positive_beta_category_is_excluded_from_the_curve():
    baseline = pl.DataFrame(
        {
            "category": ["A"],
            "price_eur": [3.5],
            "annual_quantity": [100_000.0],
            "unit_cost_eur": [2.6],
        }
    )
    elasticity = pl.DataFrame({"category": ["A"], "beta_price": [0.2]})
    curve = simulate.simulate_margin_curve(baseline, elasticity)
    assert curve.is_empty()


def test_optimal_point_is_the_true_margin_maximum():
    baseline = pl.DataFrame(
        {
            "category": ["A"],
            "price_eur": [3.5],
            "annual_quantity": [100_000.0],
            "unit_cost_eur": [2.6],
        }
    )
    elasticity = pl.DataFrame({"category": ["A"], "beta_price": [-2.0]})
    curve = simulate.simulate_margin_curve(baseline, elasticity)

    optimal_row = curve.filter(pl.col("is_optimal"))
    assert optimal_row.height == 1
    assert optimal_row["margin_eur"][0] == curve["margin_eur"].max()


def test_higher_elasticity_pushes_the_optimal_price_change_down():
    """A more elastic category (larger |beta|) should prefer a smaller (or
    more negative) price increase than an inelastic one, all else equal --
    raising price loses more volume when demand is more responsive."""
    baseline = pl.DataFrame(
        {
            "category": ["INELASTIC", "ELASTIC"],
            "price_eur": [3.5, 3.5],
            "annual_quantity": [100_000.0, 100_000.0],
            "unit_cost_eur": [2.6, 2.6],
        }
    )
    elasticity = pl.DataFrame({"category": ["INELASTIC", "ELASTIC"], "beta_price": [-0.1, -3.0]})
    curve = simulate.simulate_margin_curve(baseline, elasticity)

    optimal = curve.filter(pl.col("is_optimal")).sort("category")
    inelastic_opt = optimal.filter(pl.col("category") == "INELASTIC")["price_change_pct"][0]
    elastic_opt = optimal.filter(pl.col("category") == "ELASTIC")["price_change_pct"][0]
    assert elastic_opt <= inelastic_opt


def test_summarize_margin_opportunity_sorts_descending():
    baseline = pl.DataFrame(
        {
            "category": ["A", "B"],
            "price_eur": [3.5, 3.5],
            "annual_quantity": [100_000.0, 100_000.0],
            "unit_cost_eur": [2.6, 2.6],
        }
    )
    elasticity = pl.DataFrame({"category": ["A", "B"], "beta_price": [-0.1, -3.0]})
    curve = simulate.simulate_margin_curve(baseline, elasticity)
    opportunity = simulate.summarize_margin_opportunity(curve)
    values = opportunity["margin_change_eur"].to_list()
    assert values == sorted(values, reverse=True)
