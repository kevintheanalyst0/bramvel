"""Live-mode engine: Claude Haiku, used only when ANTHROPIC_API_KEY is set.
Same forced-tool-call, enum-constrained pattern as EATP-022's agent/llm.py
-- the model is never free to name a category or scenario type outside the
governed list; `tool_choice` forces the call, so the only possible outputs
are (a) a fully resolved structured scenario or (b) an explicit ambiguous/
unresolvable status.

docs/governance/stack.md: "Prefer Haiku; use Sonnet only where task
complexity requires it" -- classifying a short scenario description into
one of 4 scenario types x ~12 categories x one bounded numeric lever is the
same complexity class as EATP-022's own metric classification, which the
same stack.md line justifies for Haiku.
"""

from __future__ import annotations

import os

import anthropic

from . import catalog
from .types import ScenarioInput

MODEL = "claude-haiku-4-5"

_LEVER_DESCRIPTIONS = {
    "price_change": "price_change_pct: percentage price change, negative for a cut, positive for an increase, "
    "typically -20 to +20.",
    "promotion": "promo_weeks: length of the promotional campaign in weeks, typically 1-12.",
    "service_level": "new_service_level: the target cycle service level as a fraction, e.g. 0.98 for 98%.",
    "assortment": "n_skus_removed: how many of the category's lowest-revenue SKUs to discontinue.",
}


def _tool_schema(categories_by_type: dict[str, list[str]]) -> dict:
    all_categories = sorted({c for cats in categories_by_type.values() for c in cats})
    return {
        "name": "define_scenario",
        "description": "Translate a free-text business scenario description into a structured what-if "
        "simulation request, or flag it as ambiguous or unresolvable.",
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["resolved", "ambiguous", "unresolvable"],
                },
                "scenario_type": {
                    "type": "string",
                    "enum": ["price_change", "promotion", "service_level", "assortment"],
                },
                "category": {"type": "string", "enum": all_categories},
                "lever_value": {
                    "type": "number",
                    "description": " / ".join(_LEVER_DESCRIPTIONS.values()),
                },
                "lever_assumed": {
                    "type": "boolean",
                    "description": "true if the user did not state a specific lever value and you picked a "
                    "reasonable default.",
                },
                "candidate_scenario_types": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["price_change", "promotion", "service_level", "assortment"],
                    },
                    "description": "Required when status is ambiguous.",
                },
                "unresolved_term": {"type": "string"},
            },
            "required": ["status"],
            "additionalProperties": False,
        },
    }


def _system_prompt(categories_by_type: dict[str, list[str]]) -> str:
    lines = [
        "You are Bramvel's AI-assisted decision support tool. You translate a free-text business scenario "
        "(Spanish or English) into one of 4 governed what-if scenario types, never inventing a category or "
        "lever outside the lists below. If the scenario names a category not valid for its scenario type, "
        "call the tool with status ambiguous and explain in unresolved_term-style reasoning is not needed -- "
        "just pick status ambiguous.",
        "",
        "Scenario types and their lever:",
    ]
    for stype, desc in _LEVER_DESCRIPTIONS.items():
        valid = ", ".join(categories_by_type.get(stype, []))
        lines.append(f"- {stype}: {desc} Valid categories: {valid}.")
    return "\n".join(lines)


class LiveParseError(Exception):
    pass


def parse_live(text: str, cat: catalog.Catalog) -> ScenarioInput:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LiveParseError("ANTHROPIC_API_KEY not configured")

    language = catalog.detect_language(text)
    tool = _tool_schema(cat.categories_by_type)

    client = anthropic.Anthropic()
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=512,
            system=_system_prompt(cat.categories_by_type),
            tools=[tool],
            tool_choice={"type": "tool", "name": "define_scenario"},
            messages=[{"role": "user", "content": text}],
        )
    except anthropic.APIError as e:
        raise LiveParseError(f"Anthropic API call failed: {e}") from e

    tool_use = next((b for b in response.content if b.type == "tool_use"), None)
    if tool_use is None:
        raise LiveParseError("Model did not return a tool_use block")

    result = tool_use.input
    status = result.get("status")

    if status == "unresolvable":
        return ScenarioInput(
            status="unresolvable",
            language=language,
            mode="live",
            unresolved_term=result.get("unresolved_term", text.strip()),
        )

    if status == "ambiguous":
        candidates = result.get("candidate_scenario_types", [])
        options = (
            ", ".join(candidates)
            if candidates
            else "price_change, promotion, service_level, assortment"
        )
        clarification = (
            f"Tu escenario podría interpretarse de varias formas: {options}. ¿Puedes ser más específico?"
            if language == "es"
            else f"Your scenario could be read a few ways: {options}. Could you be more specific?"
        )
        return ScenarioInput(
            status="ambiguous", language=language, mode="live", clarification=clarification
        )

    scenario_type = result.get("scenario_type")
    category = result.get("category")
    lever_value = result.get("lever_value")
    if scenario_type not in _LEVER_DESCRIPTIONS or category is None or lever_value is None:
        raise LiveParseError(f"Model returned an incomplete resolved scenario: {result!r}")
    if not cat.is_valid(scenario_type, category):
        raise LiveParseError(
            f"Model returned an ungoverned category {category!r} for {scenario_type!r}"
        )

    return ScenarioInput(
        status="resolved",
        language=language,
        mode="live",
        scenario_type=scenario_type,
        category=category,
        lever_value=float(lever_value),
        lever_assumed=bool(result.get("lever_assumed", False)),
    )
