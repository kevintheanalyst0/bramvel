# EATP-014 — Executive Dashboard Platform

| | |
|---|---|
| Charter | `roadmap/charters/EATP-014.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-008, EATP-009, EATP-011 (all `Done`) |

## Objective

The single executive view: one page per committee member concern (CEO, CFO,
CCO, COO, CSCO), an executive summary with the twelve headline metrics, a
country/business-unit comparison and threshold alerting — drawing from Sales,
Inventory and Financial Intelligence with consistent, reconciled numbers and
drill-through into the domain reports. No new metrics, no new marts: this
project only recombines what EATP-008/009/011 already expose.

## How to run

```bash
cd ~/bramvel
uv sync

# Warehouse and mart_sales / mart_inventory / mart_finance must already be
# built (EATP-001/008/009/011). This project adds no new dbt models.

# Serve this dashboard (reads core, mart_sales, mart_inventory, mart_finance
# and the semantic layer live on every request):
uv run uvicorn app.main:app --app-dir projects/EATP-014 --port 8014
# -> http://localhost:8014

# For drill-through to open pre-filtered, the sibling dashboards should also
# be running:
uv run uvicorn app.main:app --app-dir projects/EATP-008 --port 8008
uv run uvicorn app.main:app --app-dir projects/EATP-009 --port 8009
uv run uvicorn app.main:app --app-dir projects/EATP-011 --port 8011
```

`uv run pytest projects/EATP-014 -q` runs this project's own tests (16
passing). Note: running the *entire* repo's test suite in one `pytest`
invocation (`uv run pytest -q` at the repo root) currently fails at
collection with `import file mismatch: imported module 'test_app'` — this is
a pre-existing condition of the repository (every EATP-0XX project has its
own `tests/test_app.py`, and most `tests/` directories are not proper
packages), reproducible on `main` before this project touched anything, not
something introduced here. Every EATP-0XX project's own README documents the
same per-project invocation for this reason.

## What was built

### 1. Dashboard (`app/`)

FastAPI + Apache ECharts, seven tabs: Executive Summary, CEO, CFO, CCO, COO,
CSCO, Country & Business Unit. Every KPI the semantic layer exposes calls
`bramvel_platform.semantic.engine.resolver.resolve()` directly (ADR-008 /
ADR-015: `net_sales`, `sales_growth_pct`, `gross_margin_pct`, `ebitda`,
`ebitda_margin_pct`, `operating_expenses`, `transactions`, `average_ticket`,
`inventory_turnover`, `days_of_inventory`, `stockout_rate_pct`,
`like_for_like_sales_pct`, `units_sold`, `sell_through_pct`,
`in_stock_rate_pct`, `excess_inventory_value`, `days_payable_outstanding`,
`revenue`). Four views need something the resolver's single grouped-aggregate
query cannot produce (the P&L waterfall's fixed step sequence, EBITDA /
EBITDA Margin % / Excess Inventory Value broken out by country or department
— `computed.py`'s `ebitda()`, `ebitda_margin_pct()` and
`excess_inventory_value()` ignore `request.dimensions` entirely, by design —
and the department-group P&L rollup) — for those, this app reads
`mart_finance` / `mart_inventory` / `core` directly, same precedent
EATP-009/010/011/012/013 set. Full metric-by-metric source list:
`docs/metric-map.md`.

### 2. Alerting on threshold breach

`_evaluate_alerts()` is a pure function (KPI values in, alert list out),
unit-tested with six synthetic-input cases. It compares Gross Margin %,
EBITDA Margin % and Shrinkage % against the FY2025 figures in
`docs/business/parameters.md` — verified to be scale-invariant ratios, so
they are valid comparisons at `dev` scale even though absolute-euro figures
are not — plus sign checks on Sales Growth %, Like-for-Like Sales % and
EBITDA that need no benchmark. Deliberately excludes Stockout Rate % /
Inventory Turnover / Days of Inventory: see "Known, permanent grain
limitation" below — a banner reading "Stockout Rate 26.9% breaches the 3.1%
target" would misrepresent a measurement-grain difference as a business
incident. At FY2025 `dev`-scale figures, zero alerts are currently active — a
verified, legitimate state (`test_executive_summary_has_no_active_alerts_at_current_scale`),
not an untested code path; `TestEvaluateAlerts` proves the mechanism fires
correctly against synthetic breaches.

### 3. Drill-through that actually preserves filter context

Rather than presenting a link nobody's destination reads, EATP-008's,
EATP-009's and EATP-011's own `app/static/index.html` were each given a
small, additive script block (see their own `<script type="module">`) that
reads `?tab=&country=` from `location.search`, switches to the requested tab,
and filters that tab's country breakdown to the requested country. Absent
query params (a plain visit to any of those dashboards) behaves exactly as
before this change — nothing about their own endpoints, metrics or tests
changed. This is a cross-project touch, flagged here for visibility even
though it isn't a new metric, mart or technology.

### 4. Data-quality finding: country-level Inventory Turnover / Stockout Rate % are a different metric, not a smaller sample

Building the Country comparison tab surfaced that `resolve("inventory_turnover",
dimensions=["store.country_code"])` returns ~113-114x for every one of the 6
countries — nowhere near the company-wide 17.7x. Investigated rather than
either shipped silently or "fixed": `store.country_code` never reaches a
warehouse-located snapshot row (`fact_inventory_snapshot.store_key = -2`),
so a per-country breakdown of Inventory Turnover or Stockout Rate %
structurally divides "COGS attributed to that country's stores" by
"on-hand value held *at those stores only*" — excluding the warehouse stock
that also serves them. Verified against the built `dev` warehouse:
warehouse-only rows are 56% of all inventory snapshot rows company-wide and
carry a 47.3% stockout rate versus 1.0% at stores, and hold the large
majority of on-hand value. This is not a resolver bug (the arithmetic is
correct for what it's dividing) and not a data-generation defect — it is a
genuine, different, narrower measurement ("store-network health") that
happens to share a metric name with the company-wide figure shown elsewhere
in this dashboard. Kept in the comparison table (it is still a legitimate
cross-country comparison in its own right) with an explicit
`by_country_inventory_note` displayed directly above the table, and the
columns relabelled "(stores only)" — never presented as directly comparable
to the 17.7x / 26.9% company-wide figures.

## Results

Measured at `dev` scale profile, FY2025 (2025-01-01 to 2025-12-31) unless
noted; as of 2025-12-31.

| | Value |
|---|---|
| Net Sales | €8.3M |
| Sales Growth % | 6.3% |
| Gross Margin % | 27.0% |
| EBITDA | €0.6M |
| EBITDA Margin % | 6.8% |
| Operating Expenses | €1.7M |
| Transactions | 229,729 |
| Average Ticket | €36.04 |
| Inventory Turnover* | 17.7× |
| Days of Inventory* | 21 days |
| Stockout Rate %* | 26.9% |
| Like-for-Like Sales % | 4.5% (avg. across 412 eligible stores) |
| Executive Summary page load event (Playwright, cold) | 241ms |

\* See "Known, permanent grain limitation" below.

## Acceptance criteria — verified

- [x] **Every number matches its domain report exactly** — every headline
      and role-page KPI calls the identical `resolve()` metric with the
      identical period as the owning domain project's own endpoint (full
      list: `docs/metric-map.md`); `test_executive_summary_matches_sales_intelligence_domain_report`
      re-asserts this by calling `resolve()` independently inside the test
      and comparing to the endpoint's own response. The four mart-direct
      views reuse the *exact same query* as their domain project's own
      endpoint (P&L waterfall/monthly trend and country comparison are
      character-for-character the same SQL as EATP-011's `/api/pnl` and
      `/api/country-comparison`; Opex-by-group is the same as EATP-011's
      `/api/budget-vs-actual`).
- [x] **No metric is defined in this project — all come from the semantic
      layer** — zero formulas reimplemented; the four mart-direct reads are
      plain column reads, never a recomputed ratio (verified in
      `docs/metric-map.md`'s per-page source column).
- [x] **Summary page loads in under 3 seconds — verified with Playwright
      (page load event), not estimated** — measured 241ms via
      `performance.getEntriesByType('navigation')[0].loadEventEnd`, headless
      Chromium, cold load. See "Results" above.
- [x] **Drill-through preserves filter context** — see "What was built" #3.
      Verified manually: opening `http://localhost:8008/?tab=store&country=ES`
      lands on EATP-008's Store Performance tab with its country map filtered
      to Spain and a dismissible "Filtered from the Executive Dashboard"
      banner.
- [x] **Mobile layout is usable on a phone viewport** — a `@media (max-width:
      860px)` breakpoint collapses the sidebar, drops KPI/grid layouts to
      fewer columns, and makes the tab bar and any wide table horizontally
      scrollable. Verified with a Playwright screenshot at 390×844 (iPhone
      12 size): `docs/screenshots/executive-summary-mobile.png`,
      `docs/screenshots/comparison-mobile.png`.

## Known, permanent grain limitation

Stockout Rate %, Inventory Turnover and Days of Inventory are measured from
`fact_inventory_snapshot`'s weekly, activity-scoped grain — a permanently
different measurement than the daily/full-assortment figures narrated in
`docs/business/parameters.md` (established by EATP-009's own validation,
`projects/EATP-009/README.md`: "Stockout rate lands within 0.3 points of the
3.1% generator parameter... reclassified... not a gap that narrows as the
generator improves"). This dashboard surfaces the three metrics with an
explicit note wherever they appear, and excludes them from the alert
banner's threshold comparisons for the same reason. Their country-level
breakdown carries an additional, separate limitation — see "What was built"
#4 above.

## Limitations

- **Stockout Rate % / Inventory Turnover / Days of Inventory are not
  directly comparable to the `docs/business/parameters.md` narrative** — see
  "Known, permanent grain limitation" above.
- **Country-level Inventory Turnover / Stockout Rate % are a different,
  narrower ("stores only") measurement than the company-wide figures shown
  elsewhere in this same dashboard** — see "What was built" #4.
- **"Business unit" is approximated by `department_group`** — no business-unit
  column exists anywhere in the warehouse (`docs/catalogs/conformed-dimensions.md`
  has no such attribute); `department_group` (Corporate / Distribution Centre
  / Regional Warehouse / Store Operations) is the nearest thing that actually
  exists at the fact grain, the same EATP-011 design decision.
- **CSCO's supply-chain page is Inventory-only, not Procurement** — EATP-010
  Procurement Intelligence is not a declared dependency of this charter
  (only EATP-008/009/011 are), so no Purchase Spend / OTIF / Supplier
  metrics appear on this dashboard.

## Permanent knowledge (Phase 5)

No new metric, dimension, fact table, mart, technology or ADR — this project
consumes existing marts and the existing semantic layer only, per its
charter's explicit scope. The one cross-project change worth flagging:
`projects/EATP-008/app/static/index.html`, `projects/EATP-009/app/static/index.html`
and `projects/EATP-011/app/static/index.html` each gained a small, additive
`location.search` reader (drill-through tab/country filtering — see "What
was built" #3) — no change to any of those projects' Python code, endpoints,
metrics, or their own test suites, all of which still pass unchanged.
