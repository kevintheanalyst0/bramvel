# EATP-004 — Enterprise Metadata Catalog

## Objective

Harvest technical metadata for every table in `core` and `mart_*` — schema,
columns, types, descriptions, row counts, freshness, owning project — and
expose it through a searchable interface. Consumers never read `raw`/`stg`
(`docs/architecture/platform.md`), so this catalog doesn't either.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Harvest (needs a built warehouse — see EATP-001's README if bramvel.duckdb
#    or bramvel_platform/transform/target/manifest.json don't exist yet)
uv run python projects/EATP-004/run_harvest.py

# 2. Serve the catalog (reads the committed snapshot, not the warehouse)
uv run uvicorn app.main:app --app-dir projects/EATP-004 --port 8004
# -> http://localhost:8004
```

The app never touches dbt artefacts or DuckDB at request time — only the
harvest step does. `uv run pytest projects/EATP-004` runs entirely against
fixtures and the committed snapshot, with no live warehouse required (CI
doesn't build one before running `pytest`, see `docs/architecture/physical.md`).

## Results

Harvested from the `dev`-profile warehouse built by EATP-001 (5 years of
history, 2021-2025):

- **25 tables**: 12 conformed dimensions + 13 fact tables. No `mart_*`
  schema exists yet — no downstream BI project (EATP-008 onward) has been
  built, so the catalog currently covers `core` only.
- **373 columns**, **308 documented (83%)** — every table itself has a
  description (100%).
- **40.1M rows** counted across all 25 tables (exact `COUNT(*)`, not an
  estimate).
- Full harvest (manifest parse + 25 row counts + freshness queries against
  the 2.8 GB warehouse file): a few seconds.
- Snapshot file: `outputs/metadata_snapshot.json`, ~180 KB.

## Acceptance criteria — verified

- [x] **Every table in `core` and `mart_*` appears with a description** —
  25/25 tables have a non-empty description, sourced from dbt's
  `manifest.json` (`schema.yml`).
- [~] **Every column appears with a description** — 308/373 (83%). The
  remaining 65 are genuine business columns EATP-001's own `schema.yml`
  never documented (e.g. `dim_customer.email`, `fact_gl_entry.account_code`)
  — see Limitations. This harvester surfaces what's on record; it doesn't
  author new documentation for another project's models.
- [x] **Row counts and last-loaded timestamps are current after a harvest**
  — both come from a live `COUNT(*)` and `MAX(loaded_at)` against the
  warehouse at harvest time, not a cached or estimated figure.
- [x] **Search returns a column by partial name in under 1 second** — the
  app loads the snapshot once at startup and searches in memory over 25
  tables / 373 columns; no request touches DuckDB.
- [x] **Harvest is idempotent** — every run replaces `outputs/metadata_snapshot.json`
  in full (no append/accumulation), and tables are sorted by `(schema, name)`
  so two runs against the same warehouse state differ only in `harvested_at`
  (`tests/test_run.py::test_two_runs_differ_only_in_harvested_at`).

## Design decisions

- **Physical stats come from DuckDB's live information schema, not dbt's
  `catalog.json`.** This project's charter explicitly separates "dbt
  artefact" harvesting from "physical statistics from DuckDB information
  schema" — and `catalog.json` needs its own `dbt docs generate` run, which
  can drift out of sync with the warehouse between harvests. Row counts are
  an exact `COUNT(*)`, not DuckDB's `estimated_size`.
- **Snapshot-based store, not a live connection.** `harvest/run.py` writes
  one JSON snapshot; `store/store.py` reads it back with zero dependency on
  dbt or DuckDB. This is why the app and its tests need no live warehouse —
  matching how EATP-002/EATP-003 already work, and required by CI, which
  runs `pytest` without building the warehouse first
  (`docs/architecture/physical.md`'s CI steps).
- **`<model>__dbt_backup` tables are invisible by construction.** The
  harvester only asks DuckDB about tables it already found in
  `manifest.json` — dbt's `delete+insert` incremental strategy leaves backup
  tables behind after a `--full-refresh`, but those never appear in the
  manifest, so they're never queried or shown.
- **Standard-column fallback descriptions, sourced from
  `docs/catalogs/conformed-dimensions.md`.** EATP-001's `schema.yml` files
  document each model's business-specific columns but don't repeat the
  boilerplate every conformed table carries (`*_key`, `*_id`, `valid_from`,
  `is_current`, `loaded_at`, `source_system`, ...). Those meanings are
  already on record once, in the catalog's own "Standard columns" section —
  `src/harvest/standard_columns.py` applies them only when dbt's manifest
  has no description at all, and only for the exact patterns that document
  names. This closed roughly two-thirds of the initial column-documentation
  gap without inventing anything; the rest (genuine business columns with no
  documented meaning anywhere) is left undocumented — see Limitations.
- **`src/harvest/` and `src/store/` load under collision-safe module
  aliases, not their bare directory names.** The charter mandates those
  exact top-level paths (unlike EATP-003, which had freedom to nest
  everything under one project-specific package). Since the whole
  `projects/` tree is collected in one pytest session, `conftest.py`,
  `app/main.py` and `run_harvest.py` each load the two packages via
  `importlib.util.spec_from_file_location` under the unique names
  `eatp004_harvest`/`eatp004_store` instead of inserting `src/` onto
  `sys.path` under the generic names `harvest`/`store`.
- **`mart_<domain>` ownership is a provisional lookup table**
  (`src/harvest/ownership.py`), not yet exercised by real data — no
  `mart_*` schema has been built. Domains with an unambiguous single BI
  project owner (sales, inventory, procurement, finance, customer, hr) are
  mapped from `roadmap/ROADMAP.md`'s project names; `logistics` and
  `customer_service` have no single obvious owner and resolve to
  `"Unassigned"` rather than a guess.

## Limitations

- **65/373 columns (17%) have no description**, all genuine business
  columns EATP-001's `schema.yml` never documented (e.g.
  `dim_customer.email`, `dim_product.product_name`,
  `fact_gl_entry.account_code`, most of `dim_date`'s calendar-part columns).
  Authoring those descriptions is EATP-001's documentation debt, not this
  project's to invent — `docs/engineering/etl.md` already requires every
  column to be documented in `schema.yml`; closing this gap means adding
  descriptions there, then re-running this harvest.
- **No `mart_*` schema exists yet.** The catalog's `mart_<domain>` ownership
  mapping and `"mart"` `kind` classification are implemented and unit-tested
  but never exercised against real data until a BI project (EATP-008
  onward) actually builds one.
- **Freshness is `MAX(loaded_at)`, not a per-source-table freshness SLA.**
  There's no documented freshness target per table to compare against —
  this catalog reports what the data's age actually is, not whether that's
  acceptable.
- **No lineage, no data-quality results, no business metric definitions** —
  by design; those are EATP-007, EATP-006 and EATP-003 respectively.
