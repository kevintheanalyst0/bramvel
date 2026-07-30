"""EATP-003's browsable KPI catalog — FastAPI API + static UI.

No charts (per docs/governance/visualization-guide.md's mapping for this
project): the interface is a catalog list — search, domain/owner/
certification filters, one entry per metric showing formula, grain, lineage
and status.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-003
REPO_ROOT = PROJECT_DIR.parents[1]  # for bramvel_platform, however this app is launched
for path in (str(REPO_ROOT), str(PROJECT_DIR / "src")):
    if path not in sys.path:
        sys.path.insert(0, path)

from eatp003.catalog_parser import parse_catalog  # noqa: E402
from eatp003.governance import load_governance  # noqa: E402
from eatp003.store import CatalogEntry, build_store  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402

_state: dict = {}

STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"


@asynccontextmanager
async def lifespan(app: FastAPI):
    registry = load_registry()
    catalog_rows = parse_catalog()
    governance = load_governance()
    _state["governance"] = governance
    _state["store"] = build_store(catalog_rows, registry, governance)
    yield


app = FastAPI(
    title="Bramvel Enterprise KPI Catalog",
    description="Governed metric catalog: ownership, certification, lineage and drift (EATP-003).",
    lifespan=lifespan,
)


class ColumnOut(BaseModel):
    table: str
    column: str


class LineageOut(BaseModel):
    kind: str
    columns: list[ColumnOut]
    computed_function: str | None = None
    blocked_reason: str | None = None


class MetricSummaryOut(BaseModel):
    name: str
    display_name: str
    domain: str
    grain: str
    status: str
    owner: str
    certification_status: str


class ChangeEventOut(BaseModel):
    date: str
    change: str
    reason: str


class MetricDetailOut(MetricSummaryOut):
    formula: str
    formula_annotation: str
    notes: str
    blocked_reason: str | None
    review_date: str
    change_history: list[ChangeEventOut]
    lineage: LineageOut


def _summary(entry: CatalogEntry) -> MetricSummaryOut:
    return MetricSummaryOut(
        name=entry.name,
        display_name=entry.display_name,
        domain=entry.domain,
        grain=entry.grain,
        status=entry.status,
        owner=entry.owner,
        certification_status=entry.certification_status,
    )


def _detail(entry: CatalogEntry) -> MetricDetailOut:
    gov = _state["governance"][entry.name]
    return MetricDetailOut(
        **_summary(entry).model_dump(),
        formula=entry.formula,
        formula_annotation=entry.formula_annotation,
        notes=entry.notes,
        blocked_reason=entry.blocked_reason,
        review_date=entry.review_date,
        change_history=[
            ChangeEventOut(date=e.date, change=e.change, reason=e.reason)
            for e in gov.change_history
        ],
        lineage=LineageOut(
            kind=entry.lineage.kind,
            columns=[ColumnOut(table=c.table, column=c.column) for c in entry.lineage.columns],
            computed_function=entry.lineage.computed_function,
            blocked_reason=entry.lineage.blocked_reason,
        ),
    )


@app.get("/api/facets")
def facets() -> dict:
    store = _state["store"]
    return {
        "domains": store.domains(),
        "owners": store.owners(),
        "certification_statuses": sorted({e.certification_status for e in store.entries}),
    }


@app.get("/api/metrics", response_model=list[MetricSummaryOut])
def list_metrics(
    q: str = "",
    domain: str | None = None,
    owner: str | None = None,
    certification_status: str | None = None,
) -> list[MetricSummaryOut]:
    store = _state["store"]
    results = store.search(
        query=q, domain=domain, owner=owner, certification_status=certification_status
    )
    return [_summary(e) for e in results]


@app.get("/api/metrics/{name}", response_model=MetricDetailOut)
def get_metric(name: str) -> MetricDetailOut:
    entry = _state["store"].get(name)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown metric: {name!r}")
    return _detail(entry)


# docs/governance/design-system.md: "No project defines its own colors, fonts,
# or chart styling. Import these assets." — served from the platform's own
# design directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
