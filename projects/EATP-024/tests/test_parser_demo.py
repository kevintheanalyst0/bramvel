"""Unit tests for the demo-mode (rule-based) parser -- the engine that runs
completely without ANTHROPIC_API_KEY, and the one evals/run_eval.py
measures. No warehouse needed: parsing never executes a query.
"""

from __future__ import annotations

from datetime import date

from eatp024_src.parser.rule_based import parse_rule_based
from eatp024_src.resolver.catalog import load_metric_registry

REGISTRY = load_metric_registry()


def test_resolved_question_carries_metric_dims_filters_period():
    parsed = parse_rule_based("What is our gross margin in Mexico last quarter?", REGISTRY)
    assert parsed.status == "resolved"
    assert parsed.metric == "gross_margin_pct"
    assert parsed.filters == {"geography.country_code": "MX"}
    assert parsed.period_start == str(date(2025, 7, 1))
    assert parsed.period_end == str(date(2025, 9, 30))
    assert parsed.language == "en"
    assert parsed.mode == "demo"


def test_spanish_question_detected_as_spanish():
    parsed = parse_rule_based("¿Cuál es nuestra rotación de inventario este año?", REGISTRY)
    assert parsed.language == "es"
    assert parsed.status == "resolved"
    assert parsed.metric == "inventory_turnover"


def test_ambiguous_question_carries_bilingual_clarification():
    parsed_en = parse_rule_based(
        "Compare inventory turnover and employee turnover this year", REGISTRY
    )
    assert parsed_en.status == "ambiguous"
    assert "Inventory Turnover" in parsed_en.clarification

    parsed_es = parse_rule_based("¿Cuál es mejor, el margen bruto o el margen ebitda?", REGISTRY)
    assert parsed_es.status == "ambiguous"
    assert "métrica" in parsed_es.clarification


def test_unresolvable_question_names_the_unresolved_term():
    parsed = parse_rule_based("What's the weather forecast for tomorrow?", REGISTRY)
    assert parsed.status == "unresolvable"
    assert parsed.unresolved_term == "What's the weather forecast for tomorrow?"


def test_unavailable_question_carries_blocked_reason():
    parsed = parse_rule_based("What is the customer lifetime value?", REGISTRY)
    assert parsed.status == "unavailable"
    assert parsed.metric == "customer_lifetime_value"
    assert parsed.blocked_reason is not None
