"""EATP-023's Executive AI Assistant -- FastAPI + Apache ECharts, same
architecture precedent as EATP-008..024 (docs/adr/ADR-008, ADR-015). Reads
`core` in-process via EATP-002's semantic engine, never raw SQL.

Every `/api/briefing/{role}` call computes live from the warehouse when one
is available (`bramvel_platform.semantic.engine.resolver.resolve()`,
exactly like EATP-014's dashboard) regardless of whether
`ANTHROPIC_API_KEY` is set -- that key only controls which engine writes the
narrative *prose* (`src/briefing/llm.py` vs. the deterministic template),
never the numbers themselves. `/api/scenarios` separately exposes the
pre-authored `data/scenarios.json` library (the charter's demo-mode
deliverable and this app's fallback when no warehouse is built yet), the
same "instant example" pattern EATP-022's `/api/examples` chips use.
"""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-023
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
SCENARIOS_PATH = PROJECT_DIR / "data" / "scenarios.json"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.briefing.pipeline import build_briefing_response  # noqa: E402
from src.briefing.roles import ROLES  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["registry"] = load_registry()
    try:
        con = get_duckdb_connection(read_only=True)
        con.execute("SELECT 1 FROM core.dim_date LIMIT 1")
        _state["con"] = con
    except Exception:
        _state["con"] = None
    _state["scenarios"] = json.loads(SCENARIOS_PATH.read_text())
    _state["scenarios_by_role"] = {}
    for s in _state["scenarios"]:
        _state["scenarios_by_role"].setdefault(s["role_code"], []).append(s)
    try:
        yield
    finally:
        if _state["con"] is not None:
            _state["con"].close()


app = FastAPI(
    title="Bramvel Executive AI Assistant",
    description="EATP-023 -- weekly briefings, anomaly detection and variance decomposition for the executive committee.",
    lifespan=lifespan,
)


@app.get("/api/meta")
def meta() -> dict:
    import os

    return {
        "mode": "live" if os.environ.get("ANTHROPIC_API_KEY") else "demo",
        "as_of_date": str(CURRENT_DATE_FOR_ANALYSIS),
        "warehouse_available": _state["con"] is not None,
        "roles": [
            {"code": r.code.lower(), "title": r.title, "remit": r.remit} for r in ROLES.values()
        ],
    }


@app.get("/api/scenarios")
def scenarios() -> list[dict]:
    return [
        {
            "role_code": s["role_code"],
            "scenario_label": s["scenario_label"],
            "week_start": s["week_start"],
            "week_end": s["week_end"],
        }
        for s in _state["scenarios"]
    ]


def _scenario_fallback(role_code: str) -> dict:
    candidates = _state["scenarios_by_role"].get(role_code.upper(), [])
    if not candidates:
        raise HTTPException(
            status_code=503, detail="Warehouse not available and no scenario on file"
        )
    return candidates[0]


@app.get("/api/briefing/{role_code}")
def briefing(role_code: str, as_of: str | None = None) -> dict:
    if role_code.lower() not in ROLES:
        raise HTTPException(
            status_code=404, detail=f"Unknown role {role_code!r}. Expected one of {sorted(ROLES)}."
        )

    if _state["con"] is None:
        return _scenario_fallback(role_code)

    as_of_date = date.fromisoformat(as_of) if as_of else CURRENT_DATE_FOR_ANALYSIS
    return build_briefing_response(_state["con"], role_code, as_of_date, _state["registry"])


@app.get("/api/scenario/{role_code}/{index}")
def scenario_detail(role_code: str, index: int) -> dict:
    candidates = _state["scenarios_by_role"].get(role_code.upper(), [])
    if index < 0 or index >= len(candidates):
        raise HTTPException(status_code=404, detail="No scenario at that index for this role")
    return candidates[index]


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
