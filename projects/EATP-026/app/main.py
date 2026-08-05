"""EATP-026's AI-Assisted Decision Support -- FastAPI + Apache ECharts, same
architecture precedent as EATP-008..025 (docs/adr/ADR-008, ADR-015).

The structured scenario builder (POST /api/scenario) always runs the real
simulation chain live, in-process -- the deterministic math in src/simulate/
never depends on ANTHROPIC_API_KEY. The API key only gates two things: (1)
free-text scenario parsing (Haiku, forced tool call) vs. the deterministic
rule-based parser, and (2) the prose explanation (Haiku rewrite of the
computed numbers) vs. the deterministic ES/EN template -- same demo/live
split as EATP-022. When free text can't be parsed at all (no scenario_type
or category match), the demo path falls back to the closest pre-authored
example in data/scenarios.json, which is what "works completely without
ANTHROPIC_API_KEY, serving from the scenario library" means for the NL box
specifically -- the builder itself never needs the library, it computes.
"""

from __future__ import annotations

import json
import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-026
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
LIBRARY_PATH = PROJECT_DIR / "data" / "scenarios.json"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.scenario import catalog, parser_llm, parser_rule_based  # noqa: E402
from src.scenario.explain_llm import explain as explain_result  # noqa: E402
from src.simulate import chain, data  # noqa: E402

from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS  # noqa: E402

_state: dict = {}
_WORD_RE = re.compile(r"[a-zA-Záéíóúñ]+")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        con = data.get_connection()
    except Exception:  # pragma: no cover -- warehouse not built yet in some envs
        con = None
    _state["con"] = con
    _state["catalog"] = catalog.build_catalog(con) if con is not None else catalog.Catalog({})
    _state["library"] = json.loads(LIBRARY_PATH.read_text()) if LIBRARY_PATH.exists() else []
    try:
        yield
    finally:
        if _state["con"] is not None:
            _state["con"].close()


app = FastAPI(
    title="Bramvel AI-Assisted Decision Support",
    description="EATP-026 -- what-if scenario simulation chaining forecasting, pricing and inventory models.",
    lifespan=lifespan,
)


class ScenarioBody(BaseModel):
    scenario_type: str
    category: str
    lever_value: float
    language: str = "en"


class NLBody(BaseModel):
    text: str


def _is_live() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _nearest_library_entry(text: str) -> dict | None:
    tokens = set(_WORD_RE.findall(text.lower()))
    best, best_score = None, 0
    for entry in _state["library"]:
        for question in (entry["question_en"], entry["question_es"]):
            score = len(tokens & set(_WORD_RE.findall(question.lower())))
            if score > best_score:
                best, best_score = entry, score
    return best if best_score >= 2 else None


def _scenario_payload(scenario_type: str, category: str, lever_value: float, language: str) -> dict:
    result = chain.run_scenario(_state["con"], scenario_type, category, lever_value)
    return {
        "result": result.to_dict(),
        "explanation": explain_result(result, language),
        "mode": "live" if _is_live() else "demo",
        "from_scenario_library": False,
    }


@app.get("/api/meta")
def meta() -> dict:
    return {
        "mode": "live" if _is_live() else "demo",
        "as_of_date": str(CURRENT_DATE_FOR_ANALYSIS),
        "warehouse_available": _state["con"] is not None,
        "scenario_types": [
            {
                "id": stype,
                "label_en": catalog.SCENARIO_TYPE_LABELS[stype]["en"],
                "label_es": catalog.SCENARIO_TYPE_LABELS[stype]["es"],
                "categories": _state["catalog"].categories_by_type.get(stype, []),
                "lever": catalog.LEVER_SPECS[stype],
            }
            for stype in catalog.SCENARIO_TYPE_KEYWORDS
        ],
    }


@app.get("/api/library")
def library() -> list[dict]:
    return [
        {k: v for k, v in entry.items() if k not in ("result", "explanation_en", "explanation_es")}
        for entry in _state["library"]
    ]


@app.get("/api/library/{scenario_id}")
def library_entry(scenario_id: str) -> dict:
    entry = next((e for e in _state["library"] if e["id"] == scenario_id), None)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown scenario id {scenario_id!r}")
    return entry


@app.post("/api/scenario")
def run_scenario(body: ScenarioBody) -> dict:
    if _state["con"] is None:
        raise HTTPException(status_code=503, detail="Warehouse not available")
    try:
        return _scenario_payload(body.scenario_type, body.category, body.lever_value, body.language)
    except chain.ScenarioError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/scenario/nl")
def run_scenario_nl(body: NLBody) -> dict:
    if _state["con"] is None:
        raise HTTPException(status_code=503, detail="Warehouse not available")

    cat = _state["catalog"]
    parsed = None
    if _is_live():
        try:
            parsed = parser_llm.parse_live(body.text, cat)
        except parser_llm.LiveParseError:
            parsed = None
    if parsed is None:
        parsed = parser_rule_based.parse(body.text, cat)

    if parsed.status == "resolved":
        payload = _scenario_payload(
            parsed.scenario_type, parsed.category, parsed.lever_value, parsed.language
        )
        payload["parsed"] = {
            "scenario_type": parsed.scenario_type,
            "category": parsed.category,
            "lever_value": parsed.lever_value,
            "lever_assumed": parsed.lever_assumed,
            "language": parsed.language,
            "mode": parsed.mode,
        }
        return payload

    fallback = _nearest_library_entry(body.text)
    if fallback is not None:
        return {
            "result": fallback["result"],
            "explanation": fallback["explanation_es"]
            if parsed.language == "es"
            else fallback["explanation_en"],
            "mode": "demo",
            "from_scenario_library": True,
            "parsed": {"status": parsed.status, "clarification": parsed.clarification},
        }

    return {
        "result": None,
        "explanation": None,
        "mode": parsed.mode,
        "from_scenario_library": False,
        "parsed": {
            "status": parsed.status,
            "clarification": parsed.clarification,
            "unresolved_term": parsed.unresolved_term,
            "language": parsed.language,
        },
    }


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
