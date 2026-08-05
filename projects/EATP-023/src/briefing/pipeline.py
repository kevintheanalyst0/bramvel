"""The one entry point both the live API (`app/main.py`) and the scenario
library builder (`scripts/build_scenarios.py`) call: compute a briefing,
narrate it (live Haiku if configured and it validates, deterministic
template otherwise), and serialize -- so the two callers can never produce a
differently-shaped or differently-computed result.
"""

from __future__ import annotations

import os
from datetime import date

import duckdb

from bramvel_platform.semantic.engine.registry import Metric

from .generator import generate_briefing
from .llm import LiveNarrativeError, build_live_narrative
from .narrative import build_narrative
from .serialize import serialize_briefing


def build_briefing_response(
    con: duckdb.DuckDBPyConnection,
    role_code: str,
    as_of_date: date,
    registry: dict[str, Metric],
    force_mode: str | None = None,
) -> dict:
    """`force_mode`: None auto-detects from `ANTHROPIC_API_KEY` (the app's
    default); "demo" or "live" forces the engine, the same explicit-mode
    convention `briefing/conversation.orchestrate_turn` (EATP-022) uses for
    its evals so a "demo" or "--live" run measures one engine, not whichever
    the environment happened to select.
    """
    briefing = generate_briefing(con, role_code, as_of_date, registry)

    template_narrative = build_narrative(briefing)
    use_live = force_mode == "live" or (
        force_mode is None and bool(os.environ.get("ANTHROPIC_API_KEY"))
    )

    mode = "demo"
    narrative = {**template_narrative, "engine": "template"}
    if use_live:
        try:
            text = build_live_narrative(briefing)
            narrative = {"lead": text, "bullets": [], "decomposition_note": None, "engine": "haiku"}
            mode = "live"
        except LiveNarrativeError:
            mode = "demo"

    return serialize_briefing(briefing, narrative, mode, from_scenario_library=False)
