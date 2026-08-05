"""The demo-mode NL engine: deterministic keyword/regex matching, no
external call, always available -- same role as EATP-022's parser/
rule_based.py plays for that project's demo mode.
"""

from __future__ import annotations

from . import catalog
from .types import ScenarioInput


def _clarification(language: str, message_en: str, message_es: str) -> str:
    return message_es if language == "es" else message_en


def parse(text: str, cat: catalog.Catalog) -> ScenarioInput:
    language = catalog.detect_language(text)

    scenario_type = catalog.match_scenario_type(text)
    if scenario_type is None:
        return ScenarioInput(
            status="unresolvable",
            language=language,
            mode="demo",
            unresolved_term=text.strip(),
        )

    category = catalog.match_category(text)
    if category is None:
        valid = ", ".join(cat.categories_by_type.get(scenario_type, []))
        return ScenarioInput(
            status="ambiguous",
            language=language,
            mode="demo",
            scenario_type=scenario_type,
            clarification=_clarification(
                language,
                f"Which category? Try one of: {valid}.",
                f"¿Qué categoría? Prueba con alguna de: {valid}.",
            ),
        )

    if not cat.is_valid(scenario_type, category):
        valid = ", ".join(cat.categories_by_type.get(scenario_type, []))
        return ScenarioInput(
            status="ambiguous",
            language=language,
            mode="demo",
            scenario_type=scenario_type,
            category=category,
            clarification=_clarification(
                language,
                f"{category} isn't usable for this scenario type at this warehouse. Try: {valid}.",
                f"{category} no es utilizable para este tipo de escenario en este warehouse. "
                f"Prueba con: {valid}.",
            ),
        )

    lever_value, was_explicit = catalog.match_lever_value(text, scenario_type)
    if not was_explicit:
        lever_value = catalog.DEFAULT_LEVER[scenario_type]

    return ScenarioInput(
        status="resolved",
        language=language,
        mode="demo",
        scenario_type=scenario_type,
        category=category,
        lever_value=lever_value,
        lever_assumed=not was_explicit,
    )
