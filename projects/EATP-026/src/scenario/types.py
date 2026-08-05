"""ScenarioInput -- the parsed, structured request both the rule-based and
the live NL engines produce, before it reaches simulate/chain.py. Mirrors
EATP-022's `ParsedQuery` shape (status/clarification/unresolved_term), the
same three-way resolved/ambiguous/unresolvable split, so the frontend can
reuse one rendering pattern for both projects' NL layers.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ScenarioInput:
    status: str  # "resolved" | "ambiguous" | "unresolvable"
    language: str  # "en" | "es"
    mode: str  # "demo" | "live"
    scenario_type: str | None = None
    category: str | None = None
    lever_value: float | None = None
    lever_assumed: bool = False
    clarification: str | None = None
    unresolved_term: str | None = None
