"""The demo-mode explanation engine: a deterministic ES/EN template over a
ScenarioResult's own fields -- no external call, always available. Every
number in the text is read straight from the result, never generated,
mirroring EATP-022's own discipline of only ever citing computed values.
"""

from __future__ import annotations

from ..simulate.types import ScenarioResult

_SCENARIO_LABEL = {
    "price_change": {"en": "price change", "es": "cambio de precio"},
    "promotion": {"en": "promotion", "es": "promoción"},
    "service_level": {"en": "service level change", "es": "cambio de nivel de servicio"},
    "assortment": {"en": "assortment change", "es": "cambio de surtido"},
}


def _format_range(value, unit: str) -> str:
    if unit == "eur":
        return f"EUR {value.low:,.0f} to EUR {value.high:,.0f}"
    if unit == "pct":
        return f"{value.low:.1%} to {value.high:.1%}"
    return f"{value.low:,.1f} to {value.high:,.1f}"


def explain(result: ScenarioResult) -> str:
    label = _SCENARIO_LABEL.get(result.scenario_type, {}).get("en", result.scenario_type)
    lines = [
        f"Simulated {label} for {result.category}, data as of {result.as_of_date}.",
        "",
    ]
    for kpi in result.kpis:
        lines.append(
            f"- {kpi.name} [{kpi.dimension}]: {_format_range(kpi.value, kpi.value.unit)}. {kpi.note}"
        )
    lines.append("")
    top_sensitivity = sorted(result.sensitivity, key=lambda s: s.swing_eur, reverse=True)
    if top_sensitivity:
        top = top_sensitivity[0]
        lines.append(
            f"Most sensitive to: {top.assumption} (swings the outcome by EUR {top.swing_eur:,.0f}). {top.note}"
        )
    lines.append(f"Confidence: {result.confidence.level} -- {result.confidence.reason}")
    lines.append("")
    lines.append(result.recommendation)
    if result.limitations:
        lines.append("")
        lines.append("Limitations: " + " ".join(result.limitations))
    lines.append("")
    lines.append(
        "This is a simulation of what the models imply, not a prediction of what will actually happen."
    )
    return "\n".join(lines)


def explain_es(result: ScenarioResult) -> str:
    label = _SCENARIO_LABEL.get(result.scenario_type, {}).get("es", result.scenario_type)
    lines = [
        f"Simulación de {label} para {result.category}, datos al {result.as_of_date}.",
        "",
    ]
    for kpi in result.kpis:
        lines.append(
            f"- {kpi.name} [{kpi.dimension}]: {_format_range(kpi.value, kpi.value.unit)}. {kpi.note}"
        )
    lines.append("")
    top_sensitivity = sorted(result.sensitivity, key=lambda s: s.swing_eur, reverse=True)
    if top_sensitivity:
        top = top_sensitivity[0]
        lines.append(
            f"Más sensible a: {top.assumption} (impacta el resultado en EUR {top.swing_eur:,.0f}). {top.note}"
        )
    lines.append(f"Confianza: {result.confidence.level} -- {result.confidence.reason}")
    lines.append("")
    lines.append(result.recommendation)
    if result.limitations:
        lines.append("")
        lines.append("Limitaciones: " + " ".join(result.limitations))
    lines.append("")
    lines.append(
        "Esto es una simulación de lo que implican los modelos, no una prediccion de lo que ocurrira."
    )
    return "\n".join(lines)


def explain_for_language(result: ScenarioResult, language: str) -> str:
    return explain_es(result) if language == "es" else explain(result)
