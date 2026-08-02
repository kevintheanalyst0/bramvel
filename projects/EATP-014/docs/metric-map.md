# EATP-014 — Metric Map

Which metric appears on which page, where it comes from, and which domain
report it must reconcile against. Per the charter's acceptance criteria:
"Every number matches its domain report exactly" and "No metric is defined
in this project — all come from the semantic layer." Every row below is
either a direct call to `bramvel_platform.semantic.engine.resolver.resolve()`
(the governed semantic layer, same function `bramvel_platform.semantic.api.app`'s
`POST /query` calls) or a plain read of a column an existing mart already
computed — never a reimplemented formula. See `app/main.py`'s module
docstring for the four things the resolver's single grouped-aggregate query
structurally cannot produce (why those four read a mart directly).

Formulas: `docs/catalogs/kpi-catalog.md`. Semantic layer status per metric:
`bramvel_platform/semantic/registry/{sales,inventory,finance}.yaml`.

---

## Executive Summary (`/api/executive-summary`)

The charter's twelve headline metrics.

| Metric | Source | Reconciles against |
|---|---|---|
| Net Sales | `resolve("net_sales")` | EATP-008 `/api/executive-summary` |
| Sales Growth % | `resolve("sales_growth_pct")` | EATP-008 `/api/executive-summary` |
| Gross Margin % | `resolve("gross_margin_pct")` | EATP-008 `/api/executive-summary` |
| EBITDA | `resolve("ebitda")` | EATP-011 `/api/pnl` |
| EBITDA Margin % | `resolve("ebitda_margin_pct")` | EATP-011 `/api/pnl` |
| Operating Expenses | `resolve("operating_expenses")` | EATP-011 `/api/pnl` |
| Transactions | `resolve("transactions")` | EATP-008 `/api/executive-summary` |
| Average Ticket | `resolve("average_ticket")` | EATP-008 `/api/executive-summary` |
| Inventory Turnover* | `resolve("inventory_turnover")` | EATP-009 `/api/network-position` |
| Days of Inventory* | `resolve("days_of_inventory")` | EATP-009 `/api/network-position` |
| Stockout Rate %* | `resolve("stockout_rate_pct")` | EATP-009 `/api/availability` |
| Like-for-Like Sales % | `resolve("like_for_like_sales_pct")`, blended across eligible stores (same averaging as EATP-008) | EATP-008 `/api/executive-summary` |

\* Grain note: measured from the weekly, activity-scoped inventory snapshot — a
permanently different grain from the daily/full-assortment figures narrated in
`docs/business/parameters.md` (established by EATP-009's own validation,
`projects/EATP-009/README.md`). Not a defect, not fixed here; excluded from
this page's alert thresholds for the same reason.

**Alerts**: a pure function (`_evaluate_alerts`, unit-tested with synthetic
inputs) compares Gross Margin %, EBITDA Margin % and Shrinkage % (fetched for
this purpose only, not a headline KPI) against the FY2025 figures in
`docs/business/parameters.md` — the only three ratios verified scale-invariant
and genuinely comparable at `dev` scale — plus sign checks on Sales Growth %,
Like-for-Like Sales % and EBITDA. At the current `dev`-scale FY2025 figures,
zero alerts are active (a checked, legitimate state — see `app/main.py`
module docstring).

## CEO (`/api/ceo`)

Cross-domain strategic view: 5-year trend, not a repeat of the summary page.

| Metric | Source | Reconciles against |
|---|---|---|
| Net Sales (FY2025) | `resolve("net_sales")` | EATP-008 |
| Sales Growth % | `resolve("sales_growth_pct")` | EATP-008 |
| Gross Margin % | `resolve("gross_margin_pct")` | EATP-008 |
| EBITDA Margin % | `resolve("ebitda_margin_pct")` | EATP-011 |
| Inventory Turnover | `resolve("inventory_turnover")` | EATP-009 |
| Net Sales, 5-year annual trend | `resolve("net_sales", dimensions=["date.year"])` | EATP-008 |
| Net Sales by country | `resolve("net_sales", dimensions=["store.country_code"])` | EATP-008 `/api/store-performance` |

## CFO (`/api/cfo`)

| Metric | Source | Reconciles against |
|---|---|---|
| Revenue | `resolve("revenue")` (alias of `net_sales`) | EATP-011 `/api/pnl` |
| EBITDA | `resolve("ebitda")` | EATP-011 `/api/pnl` |
| EBITDA Margin % | `resolve("ebitda_margin_pct")` | EATP-011 `/api/pnl` |
| Operating Expenses | `resolve("operating_expenses")` | EATP-011 `/api/pnl` |
| Days Payable Outstanding | `resolve("days_payable_outstanding")` | EATP-011 `/api/payables` |
| P&L Waterfall | `mart_finance.finance_pnl_by_department_month`, FY2025 totals | EATP-011 `/api/pnl` waterfall — identical query |
| Revenue & EBITDA monthly trend | `mart_finance.finance_pnl_by_department_month`, grouped by month | EATP-011 `/api/pnl` monthly_trend — identical query |

`ebitda()` / `ebitda_margin_pct()` ignore `request.dimensions` by design
(`computed.py`) — the waterfall and monthly trend read the mart directly for
this reason, same precedent as EATP-011's own `/api/pnl`.

## CCO (`/api/cco`)

| Metric | Source | Reconciles against |
|---|---|---|
| Net Sales | `resolve("net_sales")` | EATP-008 |
| Sales Growth % | `resolve("sales_growth_pct")` | EATP-008 |
| Average Ticket | `resolve("average_ticket")` | EATP-008 |
| Units Sold | `resolve("units_sold")` | EATP-008 |
| Like-for-Like Sales % | `resolve("like_for_like_sales_pct")`, blended | EATP-008 |
| Net Sales monthly trend (CY vs. PY) | `resolve("net_sales", dimensions=["date.year","date.month"])` | EATP-008 `/api/executive-summary` |
| Net Sales by country | `resolve("net_sales", dimensions=["store.country_code"])` | EATP-008 `/api/store-performance` |

## COO (`/api/coo`)

| Metric | Source | Reconciles against |
|---|---|---|
| Gross Margin % | `resolve("gross_margin_pct")` | EATP-008 |
| EBITDA Margin % | `resolve("ebitda_margin_pct")` | EATP-011 |
| Like-for-Like Sales % | `resolve("like_for_like_sales_pct")`, blended | EATP-008 |
| Sell-Through % | `resolve("sell_through_pct")` | EATP-009 |
| Operating Expenses | `resolve("operating_expenses")` | EATP-011 |
| Gross/EBITDA Margin % monthly trend | `mart_finance.finance_pnl_by_department_month`, grouped by month, margins computed from summed revenue/cogs/ebitda (never averaged pre-computed ratios) | EATP-011 (same mart, same aggregation) |
| Operating Expenses by business unit | `mart_finance.finance_pnl_by_department_month`, grouped by `department_group`, `department_key > 0` | EATP-011 `/api/budget-vs-actual` — same query, same -2 "Not Applicable" exclusion |

## CSCO (`/api/csco`)

| Metric | Source | Reconciles against |
|---|---|---|
| Inventory Turnover* | `resolve("inventory_turnover")` | EATP-009 `/api/network-position` |
| Days of Inventory* | `resolve("days_of_inventory")` | EATP-009 `/api/network-position` |
| Stockout Rate %* | `resolve("stockout_rate_pct")` | EATP-009 `/api/availability` |
| In-Stock Rate % | `resolve("in_stock_rate_pct")` | EATP-009 `/api/network-position` |
| Excess Inventory Value | `resolve("excess_inventory_value")`, as of history end | EATP-009 `/api/excess-and-slow-movers` |
| Stockout Rate % monthly trend | `resolve("stockout_rate_pct", dimensions=["date.year","date.month"])` | EATP-009 `/api/availability` |
| Excess Inventory Value by country | `mart_inventory.inventory_weekly_position_by_sku_location` joined to `core.dim_store`/`core.dim_warehouse`, latest snapshot | EATP-009 (same mart) |

\* Same grain note as the Executive Summary.

## Country & Business Unit Comparison (`/api/comparison`)

| Metric | Source | Reconciles against |
|---|---|---|
| Net Sales by country | `resolve("net_sales", dimensions=["store.country_code"])` | EATP-008 `/api/store-performance` |
| Gross Margin % by country | `resolve("gross_margin_pct", dimensions=["store.country_code"])` | EATP-008 (same dimension) |
| EBITDA / EBITDA Margin % by country | `mart_finance.finance_pnl_by_department_month` joined to `core.dim_department`, `country_code IS NOT NULL` | EATP-011 `/api/country-comparison` — identical query |
| Inventory Turnover by country** | `resolve("inventory_turnover", dimensions=["store.country_code"])` | Not directly comparable to EATP-009's company-wide figure — see below |
| Stockout Rate % by country** | `resolve("stockout_rate_pct", dimensions=["store.country_code"])` | Not directly comparable to EATP-009's company-wide figure — see below |
| Revenue / Opex / EBITDA by business unit (`department_group`) | `mart_finance.finance_pnl_by_department_month`, `department_key > 0` | EATP-011 `/api/budget-vs-actual` |

\*\* **Data-quality finding, not a resolver bug**: breaking Inventory Turnover
or Stockout Rate % down by `store.country_code` structurally excludes
warehouse-held stock from both the numerator and denominator (a warehouse row
never carries a `store.country_code`). Verified against the built `dev`
warehouse: warehouse-only snapshot rows are 56% of all inventory snapshot rows
company-wide and carry a 47.3% stockout rate versus 1.0% at stores, and hold
the large majority of on-hand value. The per-country columns are therefore a
different, narrower "store-network health" measurement, not a smaller sample
of the company-wide figure shown on the Executive Summary/CSCO pages — every
country would otherwise appear to have a ~113x inventory turnover, which is
real given what is actually being divided, but would mislead a reader
expecting it to compare to the 17.7x company figure. Documented in the
`by_country_inventory_note` field and shown to the user directly above the
country table (`docs/catalogs/kpi-catalog.md`'s "never invent a business
figure" is a floor, not a license to present a technically-real number without
the context that makes it not misleading).

"Business unit" has no column anywhere in the warehouse (no source system
emits it, `docs/catalogs/conformed-dimensions.md` has no such attribute).
`department_group` is used as the operative segmentation — the same EATP-011
design decision (`bramvel_platform/transform/models/marts/finance/finance_pnl_by_department_month.sql`).

---

## Drill-through

Every page links out to the relevant EATP-008/009/011 report (never
re-hosts one), carrying the active country as a `?tab=&country=` query
param. EATP-008/009/011's own `app/static/index.html` were each given a
small, additive read of `location.search` (see their own script blocks) that
switches to the requested tab and filters that tab's country breakdown —
absent params (a plain visit) behave exactly as before this was added. This
is what makes "drill-through preserves filter context" literally true rather
than a link nobody's destination reads.
