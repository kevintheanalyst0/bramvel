"""Unit tests for src/scenario/catalog.py's free-text matching -- no
warehouse needed, pure string logic."""

from __future__ import annotations

from eatp026_src.scenario import catalog


def test_match_category_english():
    assert catalog.match_category("What if we cut Beverages prices?") == "Beverages"


def test_match_category_spanish():
    assert catalog.match_category("¿Qué pasa si subimos el precio de Hogar?") == "Household"


def test_match_category_longest_phrase_wins():
    assert catalog.match_category("Health & Beauty promotion") == "Health & Beauty"


def test_match_category_none_when_absent():
    assert catalog.match_category("What if we change something?") is None


def test_match_scenario_type_price():
    assert catalog.match_scenario_type("What if we cut the price by 10%?") == "price_change"


def test_match_scenario_type_promotion():
    assert catalog.match_scenario_type("Run a promotion next month") == "promotion"


def test_match_scenario_type_service_level():
    assert catalog.match_scenario_type("Raise the service level target") == "service_level"


def test_match_scenario_type_assortment():
    assert catalog.match_scenario_type("Discontinue these SKUs") == "assortment"


def test_match_scenario_type_none_when_no_keyword():
    assert catalog.match_scenario_type("hello there") is None


def test_match_lever_value_price_change_explicit_sign():
    value, explicit = catalog.match_lever_value("cut prices by -10%", "price_change")
    assert explicit
    assert value == -10.0


def test_match_lever_value_price_change_infers_negative_from_decrease_word():
    value, explicit = catalog.match_lever_value("lower the price 10%", "price_change")
    assert explicit
    assert value == -10.0


def test_match_lever_value_price_change_infers_positive_from_increase_word():
    value, explicit = catalog.match_lever_value("raise the price 10%", "price_change")
    assert explicit
    assert value == 10.0


def test_match_lever_value_promotion_weeks():
    value, explicit = catalog.match_lever_value("run a 4 week promotion", "promotion")
    assert explicit
    assert value == 4.0


def test_match_lever_value_missing_falls_back_to_not_explicit():
    value, explicit = catalog.match_lever_value("run a promotion", "promotion")
    assert not explicit
    assert value is None


def test_detect_language_spanish_stopwords():
    assert catalog.detect_language("¿Qué pasa si subimos el precio en la tienda?") == "es"


def test_detect_language_english_default():
    assert catalog.detect_language("What if we raise the price") == "en"
