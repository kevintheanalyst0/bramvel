"""Top-level dispatcher: one entry point, `run_scenario`, for all four
scenario types (price_change, promotion, service_level, assortment).

Each of the four chain modules already computes and ranks its own
sensitivity items (per-scenario, since the assumptions that matter differ by
lever) -- there is no separate cross-scenario sensitivity engine. This module
only routes to the right chain and stamps the shared `as_of_date` every
result carries.
"""

from __future__ import annotations

from dataclasses import replace

from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS

from . import assortment, price_change, promotion, service_level
from .types import ScenarioResult

SCENARIO_TYPES = ("price_change", "promotion", "service_level", "assortment")

_LEVER_PARAM = {
    "price_change": "price_change_pct",
    "promotion": "promo_weeks",
    "service_level": "new_service_level",
    "assortment": "n_skus_removed",
}

_RUNNERS = {
    "price_change": price_change.run,
    "promotion": promotion.run,
    "service_level": service_level.run,
    "assortment": assortment.run,
}


class ScenarioError(ValueError):
    """Raised for a scenario request the chain cannot honour -- an unknown
    category, an out-of-range lever value, etc. Callers (the FastAPI layer)
    turn this into a 400, not a 500: it is a bad request, not a bug."""


def run_scenario(con, scenario_type: str, category: str, lever_value: float) -> ScenarioResult:
    if scenario_type not in _RUNNERS:
        raise ScenarioError(
            f"Unknown scenario_type={scenario_type!r}. Must be one of {SCENARIO_TYPES}."
        )
    runner = _RUNNERS[scenario_type]
    try:
        result = runner(con, category, lever_value)
    except ValueError as e:
        raise ScenarioError(str(e)) from e
    return replace(result, as_of_date=str(CURRENT_DATE_FOR_ANALYSIS))


def lever_param_name(scenario_type: str) -> str:
    return _LEVER_PARAM[scenario_type]
