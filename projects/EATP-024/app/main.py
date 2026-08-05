"""EATP-024's Natural Language Analytics interface -- FastAPI + Apache
ECharts, same architecture precedent as EATP-008..021 (docs/adr/ADR-008,
ADR-015). Reads `core` in-process via EATP-002's semantic engine
(`bramvel_platform.semantic.engine.resolver.resolve()`), never raw SQL --
this project's own charter forbids that ("No prompt causes direct SQL
execution against raw or stg").

Demo mode (ANTHROPIC_API_KEY unset) uses the deterministic rule-based
parser only -- no external call, and the same engine that evals/ measures.
Live mode (key configured) additionally tries Claude Haiku, per-question,
falling back to the rule-based parser on any failure -- see
../src/parser/parser.py.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-024
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
SCENARIOS_PATH = PROJECT_DIR / "data" / "scenarios.json"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.parser.parser import answer, parse  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["registry"] = load_registry()
    try:
        _state["con"] = get_duckdb_connection(read_only=True)
    except Exception:  # pragma: no cover -- warehouse not built yet in some envs
        _state["con"] = None
    _state["scenarios"] = json.loads(SCENARIOS_PATH.read_text())
    try:
        yield
    finally:
        if _state["con"] is not None:
            _state["con"].close()


app = FastAPI(
    title="Bramvel Natural Language Analytics",
    description="EATP-024 -- natural-language question to governed semantic-layer query.",
    lifespan=lifespan,
)


class AskBody(BaseModel):
    question: str


@app.get("/api/meta")
def meta() -> dict:
    return {
        "mode": "live" if os.environ.get("ANTHROPIC_API_KEY") else "demo",
        "as_of_date": str(CURRENT_DATE_FOR_ANALYSIS),
        "metric_count": len(_state["registry"]),
        "warehouse_available": _state["con"] is not None,
    }


@app.get("/api/examples")
def examples() -> list[dict]:
    return [
        {"language": s["language"], "question": s["question"]}
        for s in _state["scenarios"]
        if s["status"] == "resolved"
    ]


def _scenario_for(question: str) -> dict | None:
    normalized = question.strip().lower()
    for s in _state["scenarios"]:
        if s["question"].strip().lower() == normalized:
            return s
    return None


@app.post("/api/ask")
def ask(body: AskBody) -> dict:
    # An exact hit against the pre-authored scenario library answers
    # instantly, in demo mode or live -- see README "Design decisions" for
    # why the two coexist. Any other question still gets a real answer from
    # the live rule-based/LLM engine below, it just costs a query.
    cached = _scenario_for(body.question)
    if cached is not None:
        return {**cached, "mode": "demo", "from_scenario_library": True}

    registry = _state["registry"]
    parsed = parse(body.question, registry)

    if parsed.status != "resolved" or _state["con"] is None:
        return {
            "language": parsed.language,
            "mode": parsed.mode,
            "status": parsed.status,
            "clarification": parsed.clarification,
            "unresolved_term": parsed.unresolved_term,
            "metric": parsed.metric,
            "blocked_reason": parsed.blocked_reason,
            "from_scenario_library": False,
        }

    result = answer(_state["con"], parsed, registry)
    return {
        "language": parsed.language,
        "mode": parsed.mode,
        "status": result.status,
        "metric": parsed.metric,
        "metric_display_name": result.metric_display_name,
        "formula": result.formula,
        "notes": result.notes,
        "dimensions": parsed.dimensions,
        "filters": parsed.filters,
        "period_label": result.period_label,
        "as_of_date": result.as_of_date,
        "rows": result.rows,
        "error": result.error,
        "from_scenario_library": False,
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
