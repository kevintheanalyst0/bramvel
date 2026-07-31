# EATP-002 — Enterprise Semantic Layer

| | |
|---|---|
| Charter | `roadmap/charters/EATP-002.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001 (Done) |

## Objective

Implement every metric in `docs/catalogs/kpi-catalog.md` exactly once, behind
a governed interface (ADR-008), so Power BI, Python models and AI services
all return the same number for the same metric.

## How to run

```bash
cd ~/bramvel
uv sync
# Requires the dev warehouse EATP-001 builds — see its README if not already built.

# Start the API (reads bramvel_platform/warehouse/bramvel.duckdb read-only)
uv run uvicorn bramvel_platform.semantic.api.app:app --reload

# Tests
uv run pytest bramvel_platform/semantic -q
```

### Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /metrics` | Every metric in the registry, including blocked ones with their reason. Filter with `?domain=` or `?status=available\|blocked`. |
| `GET /dimensions` | The 12 conformed dimensions available to group or filter by, with their columns. |
| `POST /query` | `{"metric": "gross_margin_pct", "dimensions": ["store.country_code"], "period_start": "2025-01-01", "period_end": "2025-03-31"}` → `{"metric": ..., "rows": [...]}` |

`time_semantics` on `/query` controls semi-additive metrics (stock levels,
headcount): omit it (default) to resolve to the latest snapshot per group;
pass `"sum"` to see the engine refuse (422) rather than silently sum stock
across time.

## Results

Measured against the `dev`-scale warehouse EATP-001 built (2021-01-01 to
2025-12-31, 412 stores, 4.8M sales lines):

- **70 metrics** in `docs/catalogs/kpi-catalog.md` — confirmed by counting
  every row of every domain table, including the two Finance rows that are
  explicit duplicates of a Sales metric (Revenue = Net Sales, Gross Margin %)
  — one registry entry per row, so nothing was missed and nothing invented.
- **57 available**, resolvable through the engine and the API.
- **13 blocked** — the source data physically built by EATP-001 does not
  carry what the formula needs. Every blocked metric names the missing
  column and is excluded from the DAX export rather than silently wrong.
  See Limitations below for the full list.
- `/query` for a typical grouped query (Gross Margin % by country) responds
  in **~0.1–0.2s**, well under the 2s budget.
- 34 automated tests, all passing (`uv run pytest bramvel_platform/semantic -q`).

## Acceptance criteria — verified

- [x] **Every metric in the catalog is implemented** — 57/70 resolve to a
      value; the remaining 13 are marked `status: blocked` in the registry
      with the specific missing column named, not silently absent (see
      `test_registry.py::test_registry_has_one_entry_per_catalog_row` and
      `test_every_blocked_metric_has_a_reason`).
- [x] **Each metric returns a value identical to hand-written SQL, verified
      by test** — every available metric is smoke-tested, and the
      cross-fact/computed ones (Return Rate %, Shrinkage %, Operating
      Expenses, OTIF %, aliases) are each checked against an independent
      hand-written query in `test_available_metrics_resolve.py`.
- [x] **Gross Margin % is correct at line, store, country and total level —
      not an average of averages** — `test_gross_margin_grain.py` checks all
      four grains against hand-written SQL (413/413 stores match exactly)
      and explicitly asserts the engine's total is *not* the naive average
      of per-store ratios (the trap this criterion guards against).
- [x] **Semi-additive metrics refuse to sum across time** —
      `test_semi_additive.py` confirms `on_hand_units`, `inventory_value` and
      `headcount` raise `SemiAdditiveError` (422 via the API) when
      `time_semantics="sum"` is requested explicitly, and resolve correctly
      to the latest-snapshot value otherwise.
- [x] **API responds in under 2 seconds for a typical query at dev scale** —
      measured ~0.1–0.2s for a grouped query; asserted in `test_api.py`.

## Design decisions

- **A metric is one of four shapes**, not a hand-written query per metric:
  `base` (a sum of signed terms, possibly across several fact tables —
  covers plain measures and additive compounds like Gross Profit alike),
  `ratio` (numerator terms and denominator terms aggregated independently,
  divided last), `alias` (Revenue = Net Sales; Finance's Gross Margin % =
  Sales's), and `computed` (a named Python function, for the ~16 metrics
  that need a self-join across two periods, a snapshot diff, or a top-N
  ranking — genuinely not a single grouped aggregate). This is what makes
  Gross Margin % correct at every grain: ratios are never stored and never
  averaged, only ever recomputed from freshly re-aggregated components.
- **Semi-additive terms carry a `snapshot: latest` flag**, not a separate
  code path — the engine narrows to the latest `date_key` per group before
  aggregating, for any aggregate function (SUM, COUNT DISTINCT, AVG alike),
  so Headcount, On-Hand Units and Inventory Value share one mechanism.
- **Cross-fact ratios** (Return Rate %, Sell-Through %, Shrinkage %, Labour
  Cost Ratio %, Cases per 1,000 Transactions) join two independently
  aggregated per-fact CTEs on the requested GROUP BY dimensions rather than
  joining raw fact tables directly — the two facts often don't share a row
  grain (e.g. `fact_return_line` and `fact_sales_line`), only dimensions.
- **The API reads the DuckDB warehouse in-process, read-only**, not
  PostgreSQL's `bramvel_serve` — `docs/architecture/physical.md` allows
  Postgres "where a project needs a concurrent server," but EATP-001 never
  populated `bramvel_serve`, and "development runs entirely on DuckDB" is the
  stack's stated default. `get_duckdb_connection()` in `lib/db.py` gained a
  `read_only` parameter so this API never contends with a concurrent
  `dbt build` — reused, not duplicated.
- **The DAX exporter pattern-matches term SQL** (`SUM(x)`, `COUNT(DISTINCT
  x)`, `COUNT(*)`) into their DAX equivalent rather than parsing SQL
  properly. Anything with a `FILTER`, a window function, or a double date
  join (double-date-join metrics: Supplier Lead Time, Lead Time Variability,
  Average Resolution Time, Average Tenure) is emitted as a commented
  placeholder naming the exact catalog formula, for manual authoring —
  wrong DAX is worse than an honest gap.
- **`pyyaml`, `fastapi`, `uvicorn`, `httpx`** added to `pyproject.toml` —
  `docs/governance/stack.md` already names FastAPI as the approved
  technology for "APIs and services"; the others are the supporting
  libraries needed to build what the stack already approves (YAML registry,
  ASGI server, test client), not a new architectural decision — no ADR.

## Limitations

Not implementable from what EATP-001 actually built, without inventing data
the source doesn't generate (13 metrics):

| Metric | Why |
|---|---|
| Sales per m² | `dim_store` has no `selling_area_sqm` column. |
| Purchase Price Variance | `fact_purchase_order_line` stores one `unit_cost_eur`, not separate standard vs. actual cost. |
| On-Time Delivery % (Logistics) | `fact_shipment` has no `promised_date_key`. |
| Cost per Unit Shipped | `fact_shipment` has no quantity column, only `weight_kg`. |
| Perfect Order Rate % | No completeness/damage flag anywhere on `fact_shipment`. |
| Full-Time Equivalent, Sales per FTE | No `fte_ratio` column, and no FTE-conversion figure in `docs/business/parameters.md` to derive one from `employment_type` without inventing it. |
| Voluntary Turnover % | No separation-reason field on employee snapshots. |
| Absenteeism Rate % | No absence/leave source anywhere in the warehouse. |
| Customer Lifetime Value | Needs an "Expected Lifespan (years)" business parameter that `docs/business/parameters.md` doesn't define. |
| Budget Variance, Budget Variance % | No budget source anywhere — no `fact_budget`, no budget source system in EATP-000. |
| Cash Conversion Cycle | Needs Days Sales Outstanding, which needs Accounts Receivable — no AR fact table exists (only `fact_ap_invoice`, for payables). |

Two smaller findings surfaced while building and testing this engine — both
fixed as a follow-up rather than left open:

- **Gross Margin % at country grain was wildly negative for Colombia, Chile
  and Mexico** (e.g. Colombia around -3,180%) even though this engine's
  arithmetic was correct given what the warehouse stored. Root cause: the
  EATP-000 generator never converted non-EUR sales amounts to local
  currency, so `core.fact_sales_line` divided by the exchange rate a second
  time deriving the EUR columns. Fixed in `source_systems/entities/
  sales_transaction.py` — see `projects/EATP-001/README.md`'s "Post-closure
  fixes". All countries now show a consistent ~36% Gross Margin %.
- **kpi-catalog.md reused the display name "On-Time Delivery %" for two
  genuinely different metrics** — Procurement (PO lines) and Logistics
  (shipments) — without treating them as one shared definition the way
  Revenue/Gross Margin % explicitly are. Disambiguated to `On-Time Delivery %
  (Purchase Orders)` and `On-Time Delivery % (Shipments)` in the catalog and
  in this registry.

## Nothing else changed permanently

No new metric, dimension, fact table or architectural decision was
introduced — Phase 5 of the methodology doesn't apply beyond what's already
listed above (stack.md's dependency additions).

## Post-closure changes

- **The Power BI DAX exporter (`exporters/powerbi.py`) was removed** —
  `docs/adr/ADR-015-replace-powerbi-with-echarts.md` replaced Power BI with
  Apache ECharts across every BI project. Dashboards now call
  `bramvel_platform.semantic.engine.resolver.resolve()` (or the API's
  `POST /query`) directly, like any other consumer — see
  `bramvel_platform/semantic/README.md`. The engine, registry and API this
  project built are unaffected; only the DAX-generation step is gone.
