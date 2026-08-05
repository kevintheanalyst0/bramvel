"""EATP-022's Business Copilot -- FastAPI + Apache ECharts, same
architecture precedent as EATP-008..024 (docs/adr/ADR-008, ADR-015). Reads
`core` in-process via EATP-002's semantic engine, never raw SQL -- this
project's own charter forbids that ("No prompt causes direct SQL execution
against raw or stg").

Sessions are in-memory (a dict keyed by a server-issued session_id) -- a
demo app with no login and no need to survive a process restart, same scope
as any other project's own dev server. Demo mode (ANTHROPIC_API_KEY unset)
runs the deterministic multi-turn engine in `src/agent/conversation.py`,
falling back to it per-turn from live mode on any failure -- see
conversation.py's `orchestrate_turn`.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-022
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
SCENARIOS_PATH = PROJECT_DIR / "data" / "scenarios.json"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.agent import transcript  # noqa: E402
from src.agent.conversation import ConversationState, orchestrate_turn  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402

_state: dict = {}
_sessions: dict[str, ConversationState] = {}

# Generic, always-applicable follow-up prompts, offered alongside one
# same-domain metric suggestion -- the "suggested actions" the insights
# panel shows per visualization-guide.md.
_GENERIC_FOLLOWUPS = {
    "en": ["By country?", "And last quarter?", "By store format?"],
    "es": ["¿Por país?", "¿Y el trimestre pasado?", "¿Por formato de tienda?"],
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["registry"] = load_registry()
    try:
        _state["con"] = get_duckdb_connection(read_only=True)
    except Exception:  # pragma: no cover -- warehouse not built yet in some envs
        _state["con"] = None
    _state["conversations"] = json.loads(SCENARIOS_PATH.read_text())
    _state["scenario_index"] = {
        turn["question"].strip().lower(): (conv, turn)
        for conv in _state["conversations"]
        for turn in conv["turns"]
    }
    try:
        yield
    finally:
        if _state["con"] is not None:
            _state["con"].close()


app = FastAPI(
    title="Bramvel Business Copilot",
    description="EATP-022 -- conversational assistant over the governed semantic layer.",
    lifespan=lifespan,
)


class ChatBody(BaseModel):
    session_id: str
    question: str


def _suggested_followups(language: str, metric: str | None) -> list[str]:
    suggestions = list(_GENERIC_FOLLOWUPS.get(language, _GENERIC_FOLLOWUPS["en"]))
    if metric:
        registry = _state["registry"]
        current = registry.get(metric)
        if current is not None:
            sibling = next(
                (
                    m.display_name
                    for name, m in sorted(registry.items())
                    if m.domain == current.domain and name != metric and m.status == "available"
                ),
                None,
            )
            if sibling:
                suggestions.append(sibling)
    return suggestions[:4]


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
        {"language": conv["language"], "question": conv["turns"][0]["question"]}
        for conv in _state["conversations"]
    ]


@app.post("/api/session")
def create_session() -> dict:
    session_id = uuid.uuid4().hex
    _sessions[session_id] = ConversationState(session_id=session_id)
    return {"session_id": session_id}


@app.post("/api/chat")
def chat(body: ChatBody) -> dict:
    if body.session_id not in _sessions:
        raise HTTPException(
            status_code=404, detail="Unknown session_id -- call POST /api/session first"
        )
    state = _sessions[body.session_id]

    cached = _state["scenario_index"].get(body.question.strip().lower())
    if cached is not None:
        _conv, turn_data = cached
        return {**turn_data, "mode": "demo", "from_scenario_library": True}

    registry = _state["registry"]
    if _state["con"] is None:
        raise HTTPException(status_code=503, detail="Warehouse not available")

    turn = orchestrate_turn(_state["con"], state, body.question, registry)
    transcript.log_turn(body.session_id, turn)

    payload = {
        "language": turn.parsed.language,
        "mode": turn.parsed.mode,
        "status": turn.result.status,
        "followup": turn.followup,
        "metric": turn.parsed.metric,
        "metric_display_name": turn.result.metric_display_name,
        "formula": turn.result.formula,
        "notes": turn.result.notes,
        "dimensions": turn.parsed.dimensions,
        "filters": turn.parsed.filters,
        "period_label": turn.result.period_label,
        "as_of_date": turn.result.as_of_date,
        "rows": turn.result.rows,
        "clarification": turn.parsed.clarification,
        "unresolved_term": turn.parsed.unresolved_term,
        "blocked_reason": turn.parsed.blocked_reason,
        "error": turn.result.error,
        "from_scenario_library": False,
    }
    if turn.result.status == "resolved":
        payload["suggested_followups"] = _suggested_followups(
            turn.parsed.language, turn.parsed.metric
        )
    return payload


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
