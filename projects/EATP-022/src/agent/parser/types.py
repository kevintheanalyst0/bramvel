"""Shared result type for both parsing engines (rule_based.py, llm.py) --
kept separate from parser.py to avoid a circular import between the
orchestrator and the engines it dispatches to.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ParsedQuery:
    """The outcome of translating one natural-language question.

    `status` is one of:
      resolved      -- ready to execute against the semantic layer.
      ambiguous     -- two+ catalog metrics matched; `clarification` names
                        them and asks which one.
      unresolvable  -- no catalog metric or glossary term matched at all.
      unavailable   -- matched a real catalog metric that is `status:
                        blocked` in EATP-002's registry; `blocked_reason`
                        explains why it can't return a number.
    """

    status: str
    question: str
    language: str
    mode: str  # "demo" | "live"
    metric: str | None = None
    dimensions: list[str] = field(default_factory=list)
    filters: dict[str, object] = field(default_factory=dict)
    period_start: str | None = None
    period_end: str | None = None
    period_label: str | None = None
    clarification: str | None = None
    unresolved_term: str | None = None
    blocked_reason: str | None = None
