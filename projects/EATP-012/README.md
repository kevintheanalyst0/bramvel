# EATP-012 — Customer Intelligence

| | |
|---|---|
| Charter | `roadmap/charters/EATP-012.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001, EATP-002, EATP-003, EATP-005 (all `Done`) |

## Objective

Customer analytics on the golden customer record: who buys, how often,
retention, value and channel behaviour, at `dev` scale.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Warehouse must already be built (EATP-001). This project only adds new
#    mart models and fixes two bugs in the shared semantic engine (see
#    "What was built" below) -- it does not touch ingestion or core, so a
#    plain `dbt build` (no --full-refresh, no regenerating raw data) is
#    enough to materialize mart_customer.
uv run dbt build --project-dir bramvel_platform/transform --profiles-dir bramvel_platform/transform --select marts.customer

# 2. Serve the dashboard (reads `core`, `mart_customer` and the semantic
#    layer live on every request -- no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-012 --port 8012
# -> http://localhost:8012
```

`uv run pytest projects/EATP-012 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern -- never a bare
`uv run pytest` at the repo root (multiple projects' `tests/test_app.py`
collide under one collection root, a pre-existing, documented repo
constraint, not something this project changed).
`uv run pytest bramvel_platform -q` covers the two semantic-engine fixes
below (102 tests, all passing).

## What was built

### 1. Two bugs found and fixed in the shared semantic engine

Both predate this project (`bramvel_platform/semantic/engine/computed.py`,
written at EATP-002/003) and made the charter's Retention/Churn/Recency
figures -- and this project's CLV model, which is built directly on top of
churn_rate_pct -- wrong. Neither had been exercised by a real dashboard
before now: EATP-012 is the first project to actually consume
`customer.yaml`'s metrics. Full account in each function's own docstring;
summary:

- **Recency subtracted YYYYMMDD-formatted integers instead of real dates.**
  `{as_of_key} - MAX(d.date_key)` treats `date_key` (e.g. `20251231`) as a
  plain number. That only gives a correct day count within a single
  calendar month; across a year boundary it is off by roughly 22x
  (`20251231 - 20210101 = 41,130`, versus the true 1,825 days). Verified
  against the built `dev` warehouse: before the fix, `recency` reported a
  maximum of 20,511 days (56 years) against a warehouse whose transaction
  history only goes back to 2021-01-01 (at most ~1,825 possible days) --
  an impossible value that should have been a giveaway. Fixed by joining
  `dim_date` on both sides and using `date_diff('day', ...)` on real
  `DATE` values.
- **Every customer-grain function grouped by `customer_key`, not the
  customer.** `dim_customer` is Type 2 on loyalty_tier/registration_channel/
  marketing_consent/is_active (`core/dimensions/dim_customer.sql`), so a
  single customer's purchases are posted against a different `customer_key`
  for every version they were active under. 91% of customers (13,656 of
  15,000 at `dev` scale) carry more than one version. `active_customers`,
  `purchase_frequency`, `average_customer_value`, `retention_rate_pct`,
  `churn_rate_pct` and `recency` all built their customer sets from raw
  `customer_key`, which double-counts a real customer whenever their
  tier/channel/consent changed inside the window -- a modest ~3% inflation
  for `active_customers`' single 90-day window, but a severe error for
  `retention_rate_pct`, which intersects a *current* set against a *prior*
  set up to a year apart: verified against the built `dev` warehouse, this
  collapsed FY2025 annual retention from a true **78.7%** to a reported
  **56.3%** (churn overstated by more than 2x: 43.6% reported vs. 21.3%
  true). Found while building this project's CLV model, whose Expected
  Lifespan is `1 / churn_rate_pct` -- the bug alone would have halved every
  CLV figure in the Value tab. Fixed by resolving identity through
  `dim_customer.customer_id` (every real member, not just `is_current`,
  since a customer's key from any past version must still resolve) before
  building the set -- the same identity resolution
  `mart_customer/customer_rfm.sql` uses, for the same reason, described
  below.

Both fixes are additive/corrective to `computed.py` only -- no registry
YAML, formula, or other domain's function changed, so every other
project's already-built dashboard is unaffected (none of them consume
`customer.yaml`'s metrics). `docs/catalogs/kpi-catalog.md`'s Active
Customers formula prose ("COUNT(DISTINCT customer_key)") is unchanged --
it is read here as shorthand for "count of distinct customers", consistent
with the same table's Retention Rate % formula, which already says
"Customers", not "customer_key".

### 2. `mart_customer`

`bramvel_platform/transform/models/marts/customer/`. Three dbt tables --
every KPI on the Base Health and Retention tabs resolves through the
semantic layer directly (`active_customers`, `identification_rate_pct`,
`purchase_frequency`, `average_customer_value`, `retention_rate_pct`,
`churn_rate_pct`), unchanged from EATP-002/003 except for the two fixes
above:

| Table | Grain | Rows (`dev`) |
|---|---|---|
| `customer_rfm` | one row per current, identified customer | 15,000 |
| `customer_cohort_retention` | registration month × months since registration (2021-01 cohorts onward) | 1,830 |
| `customer_channel_migration` | (registration_channel, current_channel) pair | 12 |

24/24 dbt tests passing. Design notes worth surfacing (not bugs, but the
same identity-resolution issue as above, handled correctly from the start
in this mart, which is why the bugs above were found while building it):

- **`customer_rfm` and `customer_cohort_retention` both resolve identity
  through `customer_id` across every `dim_customer` version before
  aggregating**, exactly like the `computed.py` fix -- a customer's
  lifetime and trailing-12-month purchase history is genuinely split
  across several `customer_key` values, and joining only to the current
  version (the pattern every other mart in this warehouse uses, since none
  of them aggregate at customer grain) would silently drop most customers'
  history.
- **Cohort retention only covers registrants from 2021-01 onward** (6,797
  of 15,000, 45% at `dev` scale). 55% of customers registered before the
  warehouse's transaction history begins (2021-01-01,
  `docs/business/parameters.md`) -- their month-zero (and every
  early-tenure month) behaviour cannot be observed, so including them would
  silently understate retention for a `months_since_registration` window
  that was never actually watched. They are still counted in every other
  customer_rfm-based view (Base Health, Value, Channel Behaviour).
- **The cohort heatmap rolls monthly cohorts up to registration quarter**
  for a readable 20-row axis instead of 60 -- purely a presentation
  decision in `app/main.py`'s SQL, re-aggregated from the month-grain mart.
  The acceptance criterion ("computed on registration month, not first
  purchase") is satisfied at the data layer; `customer_cohort_retention`
  itself stays at month grain.

### 3. CLV model (`src/clv/`)

`docs/catalogs/kpi-catalog.md`'s Customer Lifetime Value entry is
`status: blocked` in `bramvel_platform/semantic/registry/customer.yaml`:
its formula needs an "Expected Lifespan (years)" business parameter that
does not exist in `docs/business/parameters.md`, and inventing one would
violate the hard rule against inventing business figures. The catalog
calls this "a simple model" pending this project's refined version.

This project's refined model, in `src/clv/model.py` (full reasoning in the
module's own docstring):

1. **Expected Lifespan is derived, not invented.** `1 / churn_rate_pct`,
   using the semantic layer's own (now-fixed) annual churn figure -- no new
   business parameter, no assumption Kevin would have to supply. Clamped to
   `[0.5, 10]` years so a near-zero churn reading can't blow the estimate up
   to an implausible number.
2. **The four catalog terms are applied per customer, not at the aggregate
   grain the catalog defines them at**, since multiplying the aggregate
   "Average Customer Value" and "Purchase Frequency" terms together at
   customer grain double-counts the customer-count denominator. Applied
   correctly, Average Order Value × Purchase Frequency reduces exactly to
   the customer's own trailing-12-month net sales, so:

   ```
   CLV = net_sales_12mo_eur × expected_lifespan_years × gross_margin_pct
   ```

3. **Gross Margin % is the customer's own trailing-12-month margin**
   (computed from `customer_rfm`'s actual net sales and cost) when they
   have trailing activity to compute one from; otherwise it falls back to
   the company FY2025 parameter (`GROSS_MARGIN`, 24.8%) -- never invented.

**Stated limitation:** a customer with no purchase in the trailing 12
months scores `net_sales_12mo_eur = 0` and therefore `CLV = 0`, even with a
large lifetime history. This is a forward-looking estimate ("what is this
customer worth going forward"), not a historical one -- the Value tab shows
lifetime net sales alongside CLV in the top-customers table so a lapsed
high-value customer is never presented as simply worthless.

### 4. Dashboard (`app/`)

FastAPI + Apache ECharts, four tabs matching the charter's report sections
(Base Health, Retention, Value, Channel Behaviour). Every KPI the semantic
layer exposes calls `bramvel_platform.semantic.engine.resolver.resolve()`
directly (ADR-008 / ADR-015); cohort retention, the CLV model and channel
migration read `mart_customer` / `core` directly, per
`docs/architecture/platform.md` ("Consumers read core and mart_* only") --
the same precedent EATP-009/010/011 set.

## Results

Measured at `dev` scale profile, FY2025 (2025-01-01 to 2025-12-31) unless
noted. All figures below are post-fix (see "What was built").

| | Value |
|---|---|
| Active Customers | 5,528 |
| Identification Rate % (overall) | 63.0% (parameter: 62%) |
| Identification Rate % — Hyper / Market / Express | 78.2% / 60.5% / 42.1% (`docs/domains/customer.md`: 78% / 41%) |
| Identification Rate % — e-commerce | 96.9% (account required at checkout) |
| Purchase Frequency | 7.5 transactions / active customer |
| Average Customer Value | €284 |
| Median Recency | 32 days |
| Retention Rate % (FY2025, annual) | 78.7% |
| Churn Rate % (FY2025, annual) | 21.3% |
| Expected Lifespan (CLV input) | 4.7 years |
| Total CLV (active base, 6,637 customers) | €7.49M |
| Average / Median CLV | €1,128 / €714 |

## Acceptance criteria — verified

- [x] **Every customer metric excludes `customer_key = -1`** -- every
      semantic customer metric already filters `customer_key <> -1`
      (`docs/catalogs/kpi-catalog.md`); `mart_customer.customer_rfm` filters
      `customer_key > 0`. Active Customers (5,528) is well below total
      loyalty membership (15,000), which it would not be if -1 were counted
      as one customer. Re-asserted in `tests/test_app.py::test_base_health_shape`.
- [x] **Identification rate is reported per store format** -- 78.2% Hyper /
      60.5% Market / 42.1% Express, resolved through
      `identification_rate_pct` with `dimensions=["store.store_format"]`
      (the governed semantic metric, not reimplemented). Re-asserted in
      `tests/test_app.py::test_base_health_shape`.
- [x] **Cohort retention is computed on registration month, not first
      purchase** -- `customer_cohort_retention.sql` groups by
      `date_trunc('month', registration_date)`; no first-purchase date
      appears anywhere in the model. Re-asserted in
      `tests/test_app.py::test_retention_shape`.
- [x] **CLV method is documented with its assumptions stated** -- full
      method above and in `src/clv/model.py`'s module docstring; every
      clamp/fallback is also surfaced as data (`CLVAssumptions`) and
      rendered verbatim in the Value tab's info note, not just in this
      README.
- [x] **The report explicitly states that store customer analysis covers
      only 62% of transactions** -- shown in the Base Health tab's coverage
      note (`docs/business/parameters.md` parameter, alongside the 63.0%
      measured at this data profile).

## Design decisions

See `src/clv/model.py` and each mart model's own header comment for full
reasoning. Summary:

- CLV's Expected Lifespan is derived from observed churn, not an invented
  parameter (see "What was built" above) -- the direct reason
  `customer_lifetime_value` was blocked in the semantic registry no longer
  applies to this project's own model, though the registry entry itself is
  left `blocked` since it still describes the catalog's original simple
  formula, not this refined one.
- Identity is resolved through `customer_id` (not `customer_key`) wherever
  this project aggregates across time -- lifetime/trailing-12-month sales,
  cohort retention, channel migration -- since `dim_customer` is Type 2 and
  a customer's `customer_key` changes with every tier/channel/consent
  version.
- The channel-migration Sankey compares two different taxonomies by design:
  `registration_channel` (app/store/web, the CRM's own join taxonomy) vs.
  the 6-channel sales taxonomy (`dim_sales_channel`) a customer's trailing-
  12-month net sales are highest in, or "Inactive" with none.

## Limitations

- **CLV is a forward-looking estimate, not a historical one** -- see "What
  was built" above. A lapsed customer with substantial lifetime value shows
  `CLV = 0`; the Value tab's top-customers table lists trailing-12-month net
  sales alongside CLV so this isn't hidden.
- **Cohort retention starts at the 2021-01 registration cohort** -- earlier
  registrants' pre-2021 activity is outside the warehouse's history window.
  See "What was built" above.
- **Customer analysis is structurally biased toward identified, large-
  format shoppers** -- store identification ranges from 42% (Express) to
  78% (Hyper), so store-channel customer metrics under-represent Express
  shoppers relative to their true share of the customer base. Stated
  directly in the Base Health tab (acceptance criterion).
- **Registration channel and current shopping channel use different
  taxonomies** (3 vs. 6 values) -- by design, not a data gap; see "Design
  decisions" above.

## Permanent knowledge (Phase 5)

- `bramvel_platform/semantic/engine/computed.py` — fixed the Recency
  day-arithmetic bug and the customer-identity (`customer_key` vs.
  `customer_id`) fan-out bug across `active_customers`,
  `purchase_frequency`, `average_customer_value`, `retention_rate_pct`,
  `churn_rate_pct` and `recency`. No formula, registry YAML, or other
  domain's function changed.
- `bramvel_platform/transform/models/marts/customer/` — new mart:
  `customer_rfm`, `customer_cohort_retention`, `customer_channel_migration`,
  `_customer__schema.yml` (24 dbt tests).
- `bramvel_platform/transform/dbt_project.yml` — added the
  `marts.customer` → `mart_customer` schema mapping.
- No new metric, dimension, fact table or ADR. The `customer_lifetime_value`
  registry entry (`bramvel_platform/semantic/registry/customer.yaml`) is
  unchanged (still `blocked`, still describing the catalog's original
  simple formula) -- this project's refined CLV model lives in
  `projects/EATP-012/src/clv/`, a project-level deliverable per the
  charter, not a semantic-layer metric.
