"""EATP-025's Intelligent Recommendations interface -- FastAPI + Apache
ECharts, same architecture precedent as EATP-008..024 (docs/adr/ADR-008,
ADR-015).

The charter scopes this project to *offline* recommendation and explicitly
excludes real-time inference and online serving, so this app never fits or
queries a model per request -- it serves `data/scenarios.json` (the
pre-authored, charter-mandated scenario library) and the evaluation numbers
`src/run_pipeline.py` already wrote to `outputs/`. The only thing that runs
per request is `src/narration.py`'s optional Claude Haiku rewrite of a
card's own already-computed text -- narration, not inference.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-025
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
OUTPUT_DIR = PROJECT_DIR / "outputs"
SCENARIOS_PATH = PROJECT_DIR / "data" / "scenarios.json"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.narration import narrate_card  # noqa: E402

from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS  # noqa: E402

_state: dict = {}


def _read_output_csv(name: str) -> list[dict]:
    path = OUTPUT_DIR / name
    if not path.exists():
        return []
    return pd.read_csv(path).to_dict(orient="records")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["scenarios"] = json.loads(SCENARIOS_PATH.read_text()) if SCENARIOS_PATH.exists() else []
    _state["scenarios_by_id"] = {c["id"]: c for c in _state["scenarios"]}
    _state["eval_personalised"] = _read_output_csv("eval_personalised_vs_baseline.csv")
    _state["eval_coldstart"] = _read_output_csv("eval_coldstart_vs_baseline.csv")
    _state["eval_basket"] = _read_output_csv("eval_basket_completion.csv")
    _state["coverage_diversity"] = _read_output_csv("coverage_diversity.csv")
    yield


app = FastAPI(
    title="Bramvel Intelligent Recommendations",
    description="EATP-025 -- market basket, collaborative filtering and content-based "
    "cold-start recommendation cards, with an honest offline evaluation.",
    lifespan=lifespan,
)


@app.get("/api/meta")
def meta() -> dict:
    pipeline_ran = bool(_state["eval_personalised"])
    return {
        "mode": "live" if os.environ.get("ANTHROPIC_API_KEY") else "demo",
        "as_of_date": str(CURRENT_DATE_FOR_ANALYSIS),
        "n_scenarios": len(_state["scenarios"]),
        "pipeline_outputs_available": pipeline_ran,
        "eval_personalised": _state["eval_personalised"],
        "eval_coldstart": _state["eval_coldstart"],
        "eval_basket": _state["eval_basket"],
        "coverage_diversity": _state["coverage_diversity"],
    }


@app.get("/api/cards")
def cards() -> list[dict]:
    return _state["scenarios"]


class NarrateBody(BaseModel):
    card_id: str


@app.post("/api/narrate")
def narrate(body: NarrateBody) -> dict:
    card = _state["scenarios_by_id"].get(body.card_id)
    if card is None:
        raise HTTPException(status_code=404, detail=f"Unknown card id {body.card_id!r}")
    text, mode = narrate_card(card)
    return {"card_id": body.card_id, "text": text, "mode": mode}


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
