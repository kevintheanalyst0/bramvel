"""Shared output shapes every scenario chain (price_change, promotion,
service_level, assortment) returns, so the app and the NL explanation layer
handle one schema regardless of scenario type.

Acceptance criteria this schema exists to satisfy (roadmap/charters/EATP-026.md):
- "Every scenario result traces back to the specific models that produced
  it" -> `ScenarioResult.trace`.
- "Uncertainty propagates through the chain and appears in the output" ->
  every KPI is a `RangeValue`, never a bare float.
- "Trade-offs are presented as ranges, never single deterministic numbers"
  -> same.
- "Sensitivity analysis identifies which assumptions matter most" ->
  `ScenarioResult.sensitivity`, sorted by swing.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RangeValue:
    low: float
    expected: float
    high: float
    unit: str  # "eur" | "pct" | "units" | "weeks" | "ratio"

    def to_dict(self) -> dict:
        return {
            "low": round(self.low, 4),
            "expected": round(self.expected, 4),
            "high": round(self.high, 4),
            "unit": self.unit,
        }


@dataclass(frozen=True)
class KPIImpact:
    name: str
    dimension: str  # "financial" | "operational" | "risk"
    value: RangeValue
    baseline: float | None
    note: str

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "dimension": self.dimension,
            "value": self.value.to_dict(),
            "baseline": round(self.baseline, 4) if self.baseline is not None else None,
            "note": self.note,
        }


@dataclass(frozen=True)
class SensitivityItem:
    assumption: str
    low_output_eur: float
    high_output_eur: float
    note: str

    @property
    def swing_eur(self) -> float:
        return abs(self.high_output_eur - self.low_output_eur)

    def to_dict(self) -> dict:
        return {
            "assumption": self.assumption,
            "low_output_eur": round(self.low_output_eur, 2),
            "high_output_eur": round(self.high_output_eur, 2),
            "swing_eur": round(self.swing_eur, 2),
            "note": self.note,
        }


@dataclass(frozen=True)
class ConfidenceAssessment:
    level: str  # "High" | "Medium" | "Low"
    reason: str

    def to_dict(self) -> dict:
        return {"level": self.level, "reason": self.reason}


@dataclass(frozen=True)
class ChartSeries:
    """Optional chart-ready payload -- shape depends on chart_type, built by
    each chain module for the frontend's charts.js call."""

    chart_type: str  # "forecast_band" | "range_bar" | "waterfall"
    payload: dict

    def to_dict(self) -> dict:
        return {"chart_type": self.chart_type, "payload": self.payload}


@dataclass(frozen=True)
class ScenarioResult:
    scenario_type: str  # "price_change" | "promotion" | "service_level" | "assortment"
    category: str
    lever: dict
    kpis: list[KPIImpact]
    sensitivity: list[SensitivityItem]
    confidence: ConfidenceAssessment
    trace: list[str]
    recommendation: str
    limitations: list[str] = field(default_factory=list)
    chart: ChartSeries | None = None
    as_of_date: str = ""

    def to_dict(self) -> dict:
        sensitivity_sorted = sorted(self.sensitivity, key=lambda s: s.swing_eur, reverse=True)
        return {
            "scenario_type": self.scenario_type,
            "category": self.category,
            "lever": self.lever,
            "kpis": [k.to_dict() for k in self.kpis],
            "sensitivity": [s.to_dict() for s in sensitivity_sorted],
            "confidence": self.confidence.to_dict(),
            "trace": self.trace,
            "recommendation": self.recommendation,
            "limitations": self.limitations,
            "chart": self.chart.to_dict() if self.chart else None,
            "as_of_date": self.as_of_date,
            "is_simulation": True,
        }
