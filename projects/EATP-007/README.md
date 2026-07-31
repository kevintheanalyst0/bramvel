# EATP-007 — Enterprise Data Lineage Framework

| | |
|---|---|
| Charter | `roadmap/charters/EATP-007.md` |
| Status | See `roadmap/ROADMAP.md` |

## Objective

Column-level lineage from source system to dashboard, and an impact
analysis capability that answers what breaks if a column changes.

## How to run

```bash
cd ~/bramvel
uv sync

# Needs a compiled dbt manifest and a built warehouse (EATP-001), and
# projects/EATP-002/outputs/measures.dax (harmless if stale/missing --
# fewer `powerbi` nodes, nothing fails).
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt compile --project-dir bramvel_platform/transform

uv run python projects/EATP-007/run_lineage.py
```

That writes `projects/EATP-007/outputs/lineage_graph.json` — the only thing
the app reads at request time:

```bash
uv run uvicorn app.main:app --app-dir projects/EATP-007 --port 8017
# open http://localhost:8017
```

Tests (no live warehouse needed — they run against fixtures and the
committed `outputs/lineage_graph.json` snapshot):

```bash
uv run pytest projects/EATP-007 -q
```

## Results

Built against the `dev` scale profile warehouse (EATP-001) and the current
semantic registry (EATP-002), `dbt compile` generated_at
`2026-07-31T04:31:25Z`:

| Source | Count |
|---|---|
| dbt models parsed (manifest + compiled SQL) | 53 |
| Documented columns traced | 928 direct lineage edges |
| Available semantic metrics wired in | 57 |
| Generated Power BI measures wired in | 28 |
| **Full graph** | **1,019 nodes, 992 edges, built in ~11s** |

By layer: `raw`=255, `seed`=3, `mdm`=15, `stg`=258, `core`=394, `table`=9
(synthetic table-grain nodes for computed-metric routing, see Design
decisions), `semantic`=57, `powerbi`=28.

## Acceptance criteria — verified

- [x] **Column-level lineage resolves for every column in `core` and
      `mart_*`.** All 394 documented `core` columns produce at least one
      lineage edge (a real upstream column, or a documented literal
      constant such as `fact_sales_line.warehouse_key`'s `-2`) — zero
      unresolved leaves. `mart_*` has no models yet (EATP-008 onward hasn't
      started); the criterion is vacuously satisfied and will exercise
      real coverage once a mart project builds one.
- [x] **Backward traversal from any mart column reaches its source system
      columns.** No `mart_*` model exists yet (see above), so this is
      verified on `core` — the deepest layer currently buildable — instead:
      `fact_sales_line.net_sales_amount_eur` traces back through 3 `stg`
      columns to 3 `raw` columns (`sales_line.gross_amount`,
      `sales_line.discount_amount`, `exchange_rate.rate_to_eur`), which
      *are* the source system's own columns (`docs/engineering/etl.md`:
      raw is "exact copy of the source, no renaming").
- [x] **Forward traversal from a source column lists every affected mart,
      metric and report.** `raw:sales_line.gross_amount` reaches 25
      semantic metrics and 9 generated Power BI measures (no report/`.pbix`
      exists per domain yet — EATP-008 onward — so "report" here is the
      Power BI measure layer that does exist, per this charter's Phase 2
      design note). 0 mart columns, for the same reason as above.
- [x] **Graph renders for a fact table with all its upstream dependencies
      in under 3 seconds.** `fact_sales_line`'s full upstream subgraph (93
      nodes, 82 edges, 28 columns traced through `stg` to `raw`) computes
      in under 1ms server-side; the browser's own render-time counter
      (`app/static/index.html`) reads ~0.01–0.02s end-to-end, screenshotted
      in `docs/screenshots/lineage-explorer.png`.

## Design decisions

- **`sqlglot` added to the stack (ADR-014)** to parse compiled dbt SQL for
  column-level lineage — `ref()`-derived model-level lineage (ADR-004)
  isn't granular enough for this charter. Validated against every
  documented column in the warehouse before adopting (see the ADR).
- **A hand-rolled AST rewrite (`src/parser/star_expand.py`) expands
  `SELECT *` inside CTEs before calling `sqlglot.lineage`.** Every `core`
  dimension ends `select * from real_members union all select * from
  special_members`, and several facts pass a CTE's columns through
  unchanged while adding computed ones. `sqlglot`'s own
  `qualify(expand_stars=True)` does not expand a wildcard sourced from a
  CTE (only from a table it has an external schema for), which left ~11%
  of columns with an ambiguous, unresolvable leaf. Expanding by hand first
  — using only the CTEs already defined in the same query, no external
  schema needed — took that to zero failures across all 456 columns tested
  during validation.
- **No schema is ever passed to `sqlglot.lineage`.** Passing the live
  DuckDB warehouse's physical schema was tried first (it fixes some
  wildcard-ambiguity cases) but a schema that includes the model's own
  target table (present because `{{ this }}` appears in every incremental
  model's own compiled SQL) made `sqlglot` emit unresolvable `Placeholder`
  leaves for surrogate-key and literal columns instead — worse than the
  problem it fixed. The star-expansion pre-pass above solves the ambiguity
  this warehouse actually has without needing a schema at all.
- **`dbt-duckdb`'s `external_location` config compiles a source read to a
  file-glob string literal** (`FROM 'bramvel_platform/data/raw/.../*.parquet'`),
  not a schema-qualified relation `sqlglot` can resolve by name. Every
  staging model reads exactly one raw/mdm source
  (`docs/engineering/etl.md`: "one model per source table", verified
  against the manifest), so an unresolved table literal in a `stg` model's
  lineage is unambiguously that model's sole source dependency — resolved
  via dbt's own `depends_on` graph instead of the physical FROM clause
  (`sql_lineage.py`'s `_sole_raw_dependency`).
- **A raw table's source system comes from the one staging model that
  reads it, not from the source node itself.** Every raw table sits under
  the single dbt source named `raw` in `_sources.yml`; the originating
  system (pos/erp/crm/wms/tms/hris/reference) only appears on the staging
  model's own folder (`stg_<system>__<table>`).
- **Semantic-layer lineage uses two different strategies depending on
  metric shape** (`src/parser/semantic.py`): `base`/`ratio`/`alias`
  metrics have a declarative `expression` string from a small, closed
  vocabulary (the same one `bramvel_platform/semantic/exporters/powerbi.py`
  already pattern-matches for DAX) — column-exact via regex. `computed`
  metrics are bespoke Python functions with dynamically-assembled SQL
  (f-strings) — not statically parseable, so lineage there is **table-level
  only**, found by walking the function's call graph within
  `engine/computed.py`. Documented as a limitation, not silently upgraded
  to a precision the source doesn't support.
- **A synthetic `table`-layer node** routes a computed metric's table-level
  edge through every column of that table, so forward impact analysis from
  any one column still reaches the metric (at the coarser grain that's
  actually known) instead of connecting to none of them.
- **No external graph library.** `docs/governance/stack.md` names none, and
  a plain adjacency-list BFS in Python is well under the charter's 3-second
  render budget at this project's scale (~1,000 nodes) — see
  `src/graph/graph.py`'s own docstring.
- **The interactive graph is hand-rolled inline SVG**, no charting/graph
  library on the approved stack, same reasoning as EATP-006's dashboard.
  Layered left-to-right by layer (raw → staging → core → semantic → Power
  BI), matching `docs/governance/visualization-guide.md`'s "source ->
  transformations -> destinations -> flow."
- **Found and fixed a pre-existing documentation gap while building this
  project**: 196 physical columns across 48 `stg`/`core` models (mostly the
  standard audit/SCD columns `_extracted_at`/`_source_system`/`_batch_id`/
  `loaded_at`/`is_inferred`/`version_number`, plus EUR-converted amounts and
  several degenerate dimensions) had no `schema.yml` description, and were
  therefore invisible to this project's manifest-driven lineage —
  `docs/engineering/etl.md` requires every column documented. Fixed
  directly in `bramvel_platform/transform/models/**/_*.yml` (EATP-001's own
  artefacts), grounded in each column's actual SQL definition, the same
  standard EATP-001's README already set for its own post-closure column-
  documentation fix. `dbt build` (476/476 tests) re-verified clean
  afterwards — description-only changes, no model logic touched.

## Limitations

- **No `mart_*` models exist yet** (EATP-008 onward hasn't started) — the
  forward-traversal and backward-traversal acceptance criteria that
  mention "mart" are verified one layer down (`core`) instead, and will
  gain real mart-layer coverage automatically (no code change needed here)
  the first time a domain project's `dbt build` adds a `mart_*` schema —
  `run_lineage.py` just needs re-running against the refreshed manifest.
- **No per-domain Power BI report (`.pbix`) exists yet** — only the
  generated DAX measures (EATP-002's `outputs/measures.dax`). "Report" in
  the acceptance criteria is read as that measure layer; a real `.pbix`
  model's table/report dependencies are out of this charter's reach until
  one exists.
- **`computed` semantic metrics trace at table grain, not column grain**
  (17 of 74 available metrics) — their SQL is assembled in Python
  (`bramvel_platform/semantic/engine/computed.py`), not declared in the
  registry, so there's no static expression to parse a column out of. See
  Design decisions.
- **A handful of registry terms use `COUNT(*)`**, which has no column to
  attribute lineage to by construction (e.g. `stockout_rate_pct`,
  `otif_pct`) — these connect at the fact-table level via the same `table`
  node mechanism as computed metrics, not a specific column.
- **Runtime lineage tracking and automated remediation are out of scope**
  per the charter — this is static lineage from the compiled build
  artefacts, not an observability system watching live query traffic.
