"""Unit tests for src/resolver -- entity resolution against the governed
catalog. No warehouse needed: metric names, display names and formulas come
from bramvel_platform/semantic/registry/*.yaml and docs/catalogs/kpi-catalog.md,
both static files.
"""

from __future__ import annotations

from eatp024_src.resolver.catalog import load_formula_text, load_metric_registry
from eatp024_src.resolver.resolve import resolve_dimension_filters, resolve_metric

REGISTRY = load_metric_registry()


def test_registry_has_every_catalog_metric():
    # docs/catalogs/kpi-catalog.md has 70 metric rows (confirmed by EATP-002's
    # own registry test) -- the same count this project's resolver must cover.
    assert len(REGISTRY) == 70


def test_exact_phrase_resolves():
    result = resolve_metric("What were our net sales?", REGISTRY)
    assert result.status == "resolved"
    assert result.metric == "net_sales"


def test_spanish_phrase_resolves_same_metric():
    result = resolve_metric("¿Cuáles fueron nuestras ventas netas?", REGISTRY)
    assert result.status == "resolved"
    assert result.metric == "net_sales"


def test_gross_margin_alias_across_domains_is_not_ambiguous():
    # Sales' gross_margin_pct and Finance's gross_margin_pct_finance are the
    # same formula (docs/catalogs/kpi-catalog.md: "One definition only") --
    # a bare "gross margin" question must resolve, not ask to disambiguate
    # between two names that mean the same thing.
    result = resolve_metric("What is our gross margin?", REGISTRY)
    assert result.status == "resolved"
    assert result.metric == "gross_margin_pct"


def test_revenue_alias_of_net_sales_is_not_ambiguous():
    # "revenue" matches both Finance's `revenue` (alias) and Sales'
    # `net_sales` (its synonym list also includes "revenue") -- both
    # canonicalize to net_sales, so resolution picks the non-alias name
    # that actually owns the formula, per resolve.py's tie-break.
    result = resolve_metric("What is our revenue?", REGISTRY)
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


def test_country_filter_detected_without_the_word_country():
    dimensions, filters = resolve_dimension_filters("What is our gross margin in Mexico?")
    assert filters == {"geography.country_code": "MX"}
    assert dimensions == []


def test_group_by_country_trigger():
    dimensions, filters = resolve_dimension_filters("What were net sales by country?")
    assert dimensions == ["geography.country_code"]
    assert filters == {}


def test_formula_text_matches_kpi_catalog_for_net_sales():
    formulas = load_formula_text()
    assert formulas["Net Sales"] == "SUM(net_sales_amount_eur)"
