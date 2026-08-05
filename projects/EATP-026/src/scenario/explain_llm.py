"""Live-mode explanation: Claude Haiku rewrites a ScenarioResult's own
already-computed numbers into fluent prose -- narration, not inference, the
same distinction EATP-025's src/narration.py draws for its own Haiku call.
The model is given only the result's own fields as context and instructed
never to state a number it wasn't given, so a live explanation can never
introduce a figure this project didn't compute.
"""

from __future__ import annotations

import json
import os

import anthropic

from ..simulate.types import ScenarioResult
from .explain_template import explain_for_language

MODEL = "claude-haiku-4-5"

_SYSTEM = """You are Bramvel's AI-assisted decision support tool, writing the explanation for a \
what-if simulation result to a retail operations or merchandising manager. You are given the \
simulation's own computed numbers as JSON -- state ONLY those numbers, never invent, round \
loosely, or restate them differently than given. Never claim the simulation predicts what will \
happen; it shows what the underlying models imply under stated assumptions. Be direct and \
concise: 4-6 sentences. Always end by naming the single most important source of uncertainty, \
from the sensitivity list. Write in the language given (en or es)."""


class LiveExplainError(Exception):
    pass


def explain_live(result: ScenarioResult, language: str) -> str:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LiveExplainError("ANTHROPIC_API_KEY not configured")

    client = anthropic.Anthropic()
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=500,
            system=_SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": f"Language: {language}\n\nSimulation result:\n{json.dumps(result.to_dict(), indent=2)}",
                }
            ],
        )
    except anthropic.APIError as e:
        raise LiveExplainError(f"Anthropic API call failed: {e}") from e

    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise LiveExplainError("Model returned no text")
    return text


def explain(result: ScenarioResult, language: str) -> str:
    """Live explanation when available, deterministic template fallback on
    any failure -- same per-call fallback discipline as EATP-022's
    conversation.py `orchestrate_turn`."""
    try:
        return explain_live(result, language)
    except LiveExplainError:
        return explain_for_language(result, language)
