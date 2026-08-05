"""Unit tests for src/agent/resolver -- entity resolution against the
governed catalog. No warehouse needed: metric names, display names and
formulas come from bramvel_platform/semantic/registry/*.yaml and
docs/catalogs/kpi-catalog.md, both static files.
"""

from __future__ import annotations

from eatp022_src.agent.resolver.catalog import load_formula_text, load_metric_registry
from eatp022_src.agent.resolver.resolve import resolve_dimension_filters, resolve_metric

REGISTRY = load_metric_registry()


def test_registry_has_every_catalog_metric():
    assert len(REGISTRY) == 70


def test_exact_phrase_resolves():
    result = resolve_metric("What were our net sales?", REGISTRY)
    assert result.status == "resolved"
    assert result.metric == "net_sales"


def test_genuinely_competing_metrics_are_ambiguous():
    result = resolve_metric("Compare inventory turnover and employee turnover this year", REGISTRY)
    assert result.status == "ambiguous"
    labels = {c.label for c in result.candidates}
    assert labels == {"Inventory Turnover", "Turnover Rate %"}


def test_off_catalog_question_is_unresolvable():
    result = resolve_metric("What's the weather forecast for tomorrow?", REGISTRY)
    assert result.status == "unresolvable"
    assert result.metric is None


def test_blocked_metric_is_unavailable_with_reason():
    result = resolve_metric("What is the customer lifetime value?", REGISTRY)
    assert result.status == "unavailable"
    assert result.metric == "customer_lifetime_value"
    assert "Expected Lifespan" in result.blocked_reason


def test_store_format_does_not_inject_a_store_channel_filter():
    # Regression: bare "store"/"tienda" used to be a CHANNEL_VALUES entry,
    # so "by store format?" falsely picked up sales_channel.channel_name =
    # Store on top of the intended store.store_format dimension. Found
    # while building this project's multi-turn conversations.
    dimensions, filters = resolve_dimension_filters("by store format?")
    assert dimensions == ["store.store_format"]
    assert filters == {}


def test_in_store_channel_filter_still_detected():
    _dimensions, filters = resolve_dimension_filters("What is the return rate in store?")
    assert filters == {"sales_channel.channel_name": "Store"}


def test_formula_text_matches_kpi_catalog_for_net_sales():
    formulas = load_formula_text()
    assert formulas["Net Sales"] == "SUM(net_sales_amount_eur)"
