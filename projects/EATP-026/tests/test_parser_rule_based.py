"""Unit tests for src/scenario/parser_rule_based.py -- a hand-built Catalog
stands in for build_catalog(con), so no warehouse is needed."""

from __future__ import annotations

from eatp026_src.scenario import catalog, parser_rule_based

CATALOG = catalog.Catalog(
    categories_by_type={
        "price_change": ["Beverages", "Household"],
        "promotion": ["Beverages", "Household", "Grocery"],
        "service_level": ["Household", "Pet"],
        "assortment": ["Household", "Fresh Food"],
    }
)


def test_resolved_price_change():
    result = parser_rule_based.parse("What if we cut Beverages prices by 10%?", CATALOG)
    assert result.status == "resolved"
    assert result.scenario_type == "price_change"
    assert result.category == "Beverages"
    assert result.lever_value == -10.0
    assert not result.lever_assumed


def test_resolved_uses_default_lever_when_not_stated():
    result = parser_rule_based.parse("What if we discontinue some Household SKUs?", CATALOG)
    assert result.status == "resolved"
    assert result.scenario_type == "assortment"
    assert result.lever_assumed
    assert result.lever_value == catalog.DEFAULT_LEVER["assortment"]


def test_unresolvable_when_no_scenario_type_keyword():
    result = parser_rule_based.parse("asdkjaskjd nonsense", CATALOG)
    assert result.status == "unresolvable"
    assert result.unresolved_term == "asdkjaskjd nonsense"


def test_ambiguous_when_scenario_type_found_but_no_category():
    result = parser_rule_based.parse("What if we change the price?", CATALOG)
    assert result.status == "ambiguous"
    assert result.scenario_type == "price_change"
    assert result.clarification is not None


def test_ambiguous_when_category_not_valid_for_scenario_type():
    # Grocery has no usable price elasticity in this hand-built catalog.
    result = parser_rule_based.parse("What if we cut Grocery prices?", CATALOG)
    assert result.status == "ambiguous"


def test_language_detection_spanish():
    result = parser_rule_based.parse("¿Qué pasa si subimos el precio de Household un 5%?", CATALOG)
    assert result.language == "es"
    assert result.status == "resolved"
