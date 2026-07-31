# EATP-008 — Sales Intelligence

| | |
|---|---|
| Charter | `roadmap/charters/EATP-008.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001, EATP-002, EATP-003 (all `Done`) |

## Objective

The sales analytical layer: a `mart_sales` dbt schema plus a dashboard
answering how revenue, margin and volume perform across product, store,
channel and time, at `dev` scale.

## Post-closure rebuild (2026-07-31)

The original Power BI deliverable (PBIP + TMDL project) could not be opened
or verified from this environment — no Windows GUI application to drive.
`docs/adr/ADR-015-replace-powerbi-with-echarts.md` replaced Power BI
platform-wide with FastAPI + Apache ECharts, verified with Playwright, the
same pattern already proven on EATP-003/004/006/007. This README describes
the rebuilt presentation layer.

**`mart_sales` itself was not touched** — same two dbt tables, same tests,
same reconciliation, unchanged since the original build. Only
`projects/EATP-008/app/` and its docs were rebuilt; see
`projects/EATP-008/docs/model.md` for the full account of what changed and
why.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Warehouse must already be built (EATP-001) — this project reads it.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt build --project-dir bramvel_platform/transform --select marts.sales

# 2. Serve the dashboard (reads `core` live via the semantic layer on every
#    request — no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-008 --port 8008
# -> http://localhost:8008
```

`uv run pytest projects/EATP-008 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern — never a bare
`uv run pytest` at the repo root.

## What was built

### 1. `mart_sales` — unchanged

`bramvel_platform/transform/models/marts/sales/`. Two dbt tables, daily
grain (weekly/monthly answered by rolling up through `dim_date`, not
separate physical tables). 32 schema tests + 2 singular reconciliation
tests against `core`, all still passing. Full detail in
`projects/EATP-008/docs/model.md`'s "Grain and tables" section.

### 2. Dashboard (`app/`)

FastAPI + Apache ECharts, five tabs matching the charter's report sections.
Every number calls `bramvel_platform.semantic.engine.resolver.resolve()`
directly — never a re-implemented formula, never a read against
`mart_sales` (the semantic layer resolves independently from `core`, proven
to reconcile to the mart's own totals). Full architecture, per-page metric
mapping and the Like-for-Like/period-to-date framing are in
`projects/EATP-008/docs/model.md`.

## Results

Measured at `dev` scale profile (2021-01-01 to 2025-12-31):

| | |
|---|---|
| `sales_daily_by_store_product_channel` | 4,794,732 rows (unchanged) |
| `sales_daily_by_store_channel` | 527,202 rows (unchanged) |
| Net Sales, FY2025 (Executive Summary) | €122.1M |
| Net Sales, full history (Promotions/Channel/Store/Product pages) | €558,764,882.64 |
| Transactions, FY2025 | 229,729 |
| **Page load, measured with Playwright** | **1.95s** |
| Browser console errors across all 5 tabs | 0 |
| dbt tests on `mart_sales` | 34/34 passing (unchanged) |
| This project's own tests (`tests/test_app.py`) | 6/6 passing |

## Acceptance criteria — verified

- [x] **Every sales metric matches the semantic layer exactly** — every
      number is a direct call to the semantic layer's own `resolve()`
      function; there is no second formula anywhere in `app/` to disagree
      with it.
- [x] **Like-for-Like excludes stores trading under 365 days at period
      start** — enforced inside the semantic layer's own
      `like_for_like_sales_pct` computed metric
      (`bramvel_platform/semantic/engine/computed.py`), not reimplemented
      here. The format-change half of the rule remains a documented no-op
      against this synthetic warehouse (no format history in `dim_store`).
- [x] **Report loads in under 5 seconds at `dev` scale — verified with
      Playwright (page load event), not estimated** — measured **1.95s**
      (`page.goto(url, wait_until="networkidle")`).
- [x] **Mart totals reconcile to `core` within EUR 0.01** — unchanged,
      still passing (`mart_sales` itself untouched).
- [x] **Report answers each of the five defined business questions without
      ad-hoc SQL** — all five tabs render from `/api/*` endpoints backed by
      the semantic layer; no SQL is written or run outside it.

## Design decisions

See `projects/EATP-008/docs/model.md` for the full account, including:
why the presentation layer reads the semantic layer instead of the mart,
how the Store Performance map sources its GeoJSON, the concurrency bug this
rebuild found and fixed (a shared DuckDB connection executed from multiple
threadpool threads at once — `main.py` now uses `.cursor()` per request),
and why Like-for-Like is presented as an average across eligible stores
rather than a single blended figure.

## Limitations

- **`dim_promotion` carries no real mechanic/funding attributes** — the
  Promotions page splits by promoted/not-promoted (`promotion_key`) but not
  by promotion type, per EATP-001's documented limitation (no
  `promotion_id` in the source).
- **Average Ticket is ~€530 at `dev` scale, not the documented ~€33** — a
  pre-existing EATP-000/001 generator defect (unit price distribution never
  calibrated against `STORE_AVERAGE_TICKET_EUR`), unrelated to this
  project and out of its scope to fix. Every ratio metric is unaffected;
  only absolute EUR figures inherit the inflation.

## Permanent knowledge (Phase 5)

- `docs/adr/ADR-015-replace-powerbi-with-echarts.md` — new ADR, recorded in
  `docs/adr/INDEX.md`.
- `docs/governance/stack.md` — Power BI Desktop row replaced with Apache
  ECharts.
- `docs/governance/design-system.md` — `platform/design/powerbi-theme.json`
  replaced with `platform/design/echarts-theme.js` in "Implementation
  assets."
- `bramvel_platform/semantic/exporters/powerbi.py` removed (EATP-002); see
  `bramvel_platform/semantic/README.md` and `projects/EATP-002/README.md`'s
  "Post-closure changes."
- `roadmap/charters/EATP-008.md` through `EATP-015.md` — every
  `powerbi/*.pbix` deliverable row replaced with `app/` + `app/static/`;
  Power-BI-dependent language removed from scope bullets.
- No new metric, dimension or business term was introduced.
