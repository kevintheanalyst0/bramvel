"""EATP-027's Platform Portal -- the single entry point for the whole
27-project platform, opened by run_platform.py alongside every child
project's own uvicorn process.

Unlike every other consumption-layer project, this one has no live query at
all: it serves the static SPA and the static data/portfolio.json registry
build_portfolio_data.py already generated. That is a deliberate choice, not
a missing feature -- see the charter's Notes and this project's README:
keeping every page a plain `fetch()` against a static JSON file is what
would let a future static export (Kevin's Netlify-hosted portfolio) serve
this exact same frontend unchanged.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-027
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
# portfolio.json now lives under platform/design/static/ (build_portfolio_data.py's
# OUTPUT_PATH) so every project's sidebar can read the identical file this
# route serves -- /data is kept as its own mount only so the portal frontend's
# existing `fetch('/data/portfolio.json')` and test_app.py don't need to change.
DATA_DIR = DESIGN_DIR / "static"

app = FastAPI(
    title="Bramvel Platform Portal",
    description="EATP-027 -- single entry point for all 27 EATP projects.",
)

# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/data", StaticFiles(directory=str(DATA_DIR)), name="data")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
