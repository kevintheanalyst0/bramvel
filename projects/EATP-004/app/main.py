"""EATP-004's browsable metadata catalog -- FastAPI API + static UI.

No charts (per docs/governance/visualization-guide.md's mapping for this
project): "Reads as an enterprise asset explorer: tables, views, reports,
glossary, tags, classifications, relationships." Of that list, only tables
and columns have a harvested data source and are in this project's scope
(views/reports/glossary/tags/classifications belong to other projects or
don't exist yet) -- the interface shows exactly what was actually harvested.

Serves entirely from the committed snapshot (`store/store.py`'s
`MetadataStore`) -- no dbt artefacts or live DuckDB connection at request
time, so `search returns a column by partial name in under 1 second`
(the charter's acceptance criterion) is a property of in-memory filtering
over a few hundred rows, not a database query.
"""

from __future__ import annotations

import importlib.util
import sys
from contextlib import asynccontextmanager
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-004
REPO_ROOT = PROJECT_DIR.parents[1]
SRC = PROJECT_DIR / "src"


def _load_package(unique_name: str, package_dir: Path):
    if unique_name in sys.modules:
        return sys.modules[unique_name]
    spec = importlib.util.spec_from_file_location(
        unique_name,
        package_dir / "__init__.py",
        submodule_search_locations=[str(package_dir)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


_load_package("eatp004_store", SRC / "store")

from eatp004_store.store import MetadataStore, TableEntry  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

_state: dict = {}

STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["store"] = MetadataStore.from_file()
    yield


app = FastAPI(
    title="Bramvel Enterprise Metadata Catalog",
    description="Searchable technical catalog of every core/mart_* table and column (EATP-004).",
    lifespan=lifespan,
)


class ColumnOut(BaseModel):
    name: str
    data_type: str
    is_nullable: bool
    description: str


class TableSummaryOut(BaseModel):
    # "schema" shadows BaseModel's own (deprecated) `.schema()` method --
    # aliased so the wire format still says "schema" (matching the snapshot
    # JSON and the static UI's JS) without the field ever being accessed as
    # a plain Python attribute named `schema`.
    model_config = ConfigDict(populate_by_name=True)

    schema_name: str = Field(alias="schema")
    name: str
    kind: str
    description: str
    owner_project: str
    materialization: str
    row_count: int
    last_loaded_at: str | None
    column_count: int


class TableDetailOut(TableSummaryOut):
    columns: list[ColumnOut]


def _summary(t: TableEntry) -> TableSummaryOut:
    return TableSummaryOut(
        schema=t.schema,
        name=t.name,
        kind=t.kind,
        description=t.description,
        owner_project=t.owner_project,
        materialization=t.materialization,
        row_count=t.row_count,
        last_loaded_at=t.last_loaded_at,
        column_count=len(t.columns),
    )


@app.get("/api/facets")
def facets() -> dict:
    store = _state["store"]
    return {
        "schemas": store.schemas(),
        "owners": store.owners(),
        "kinds": sorted({t.kind for t in store.tables}),
    }


@app.get("/api/coverage")
def coverage() -> dict:
    store = _state["store"]
    return {
        "harvested_at": store.harvested_at,
        "dbt_manifest_generated_at": store.dbt_manifest_generated_at,
        **store.coverage(),
    }


@app.get("/api/tables", response_model=list[TableSummaryOut])
def list_tables(
    q: str = "",
    schema: str | None = None,
    owner_project: str | None = None,
    kind: str | None = None,
) -> list[TableSummaryOut]:
    store = _state["store"]
    results = store.search(query=q, schema=schema, owner_project=owner_project, kind=kind)
    return [_summary(t) for t in results]


@app.get("/api/tables/{schema}/{name}", response_model=TableDetailOut)
def get_table(schema: str, name: str) -> TableDetailOut:
    store = _state["store"]
    t = store.get(schema, name)
    if t is None:
        raise HTTPException(status_code=404, detail=f"Unknown table: {schema}.{name}")
    return TableDetailOut(
        **_summary(t).model_dump(),
        columns=[
            ColumnOut(
                name=c.name,
                data_type=c.data_type,
                is_nullable=c.is_nullable,
                description=c.description,
            )
            for c in t.columns
        ],
    )


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
