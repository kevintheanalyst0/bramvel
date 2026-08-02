# EATP-013 — Human Resources Intelligence

| | |
|---|---|
| Charter | `roadmap/charters/EATP-013.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001, EATP-002, EATP-003 (all `Done`) |

## Objective

Workforce analytics on the monthly employee snapshot: headcount, cost,
turnover, tenure and store-operations labour productivity, at `dev` scale.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Warehouse must already be built (EATP-001). This project only adds new
#    mart models and fixes one bug in the shared semantic engine (see "What
#    was built" below) -- it does not touch ingestion or core, so a plain
#    `dbt build` (no --full-refresh, no regenerating raw data) is enough to
#    materialize mart_hr.
uv run dbt build --project-dir bramvel_platform/transform --profiles-dir bramvel_platform/transform --select marts.hr

# 2. Serve the dashboard (reads `core`, `mart_hr` and the semantic layer
#    live on every request -- no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-013 --port 8013
# -> http://localhost:8013
```

`uv run pytest projects/EATP-013 -q` runs this project's own tests.
`uv run pytest bramvel_platform/semantic -q` covers the shared engine fix
below (37 tests, all passing).

## What was built

### 1. A bug found and fixed in the shared semantic engine

`bramvel_platform/semantic/engine/computed.py`'s `turnover_rate_pct`
undercounted leavers for any period longer than one month. It compared the
last snapshot before the period against the *union* of every employee
present in any snapshot inside the period -- so an employee who left in,
say, June was still a member of that union (they were present in
January-May) and was never counted as a leaver at all. Correct only for a
single-month period, where the union and "the last month" are the same set.

Not caught earlier: no dashboard had called this metric with a period
longer than a month before this project's FY2025 KPI. Verified against the
built `dev` warehouse: the old query found 2,233 FY2025 leavers; the
correct, month-by-month count is 7,716 (independently confirmed by
`hr_turnover_by_department_month.sql`, which sums to the same figure using
the corrected method). FY2025 Turnover Rate % moved from a wrong 7.0% to a
correct 24.2%. Same class of bug as the two EATP-012 found and fixed in the
customer domain of this file -- a shared function nobody had exercised at
the relevant grain yet. Fixed in place, with a regression test suite at
`bramvel_platform/semantic/tests/test_turnover_rate_pct.py` (verified
independently against hand-written SQL, not a copy of the fixed query).

No registry YAML or formula changed -- the fix is internal to the function.

### 2. `mart_hr`

`bramvel_platform/transform/models/marts/hr/`. Five dbt tables:

| Table | Grain | Rows (`dev`) |
|---|---|---|
| `hr_workforce_by_department_month` | department × month | 10,800 |
| `hr_turnover_by_department_month` | department × month (2021-02 onward) | 10,620 |
| `hr_tenure_cohort_survival` | hire month × employment type × months since hire | 3,670 |
| `hr_tenure_distribution_by_department` | department group × country × tenure bucket, as of 2025-12-31 | 36 |
| `hr_labour_cost_vs_sales_store_ops` | country × month, store operations only | 360 |

33/33 dbt tests passing. Design notes (full reasoning in each model's own
header comment):

- **Turnover leaver detection** uses snapshot presence month-over-month
  (present in M-1, absent in M), the same method the now-fixed
  `turnover_rate_pct` uses. **Voluntary Turnover %** is not computed --
  `bramvel_platform/semantic/registry/hr.yaml` marks it `blocked` (no
  separation-reason field anywhere in the source). What the source *does*
  carry is `employment_type`, so leavers are split into
  `seasonal_contract_end_leavers_count` (an expected, planned contract end)
  and `other_leavers_count` -- real, observable data, deliberately not
  labelled voluntary/involuntary.
- **Tenure** uses `dim_employee.valid_from` as a hire-date proxy (no
  explicit `hire_date` in the source; same proxy
  `bramvel_platform/semantic/registry/hr.yaml`'s `average_tenure` uses).
  This left-censors anyone employed since the 2021-01-01 history start --
  their true hire date is earlier and unknown, so their measured tenure is
  an understatement, not an error. Cohorts in
  `hr_tenure_cohort_survival` start at 2021-02 for the same reason (the
  2021-01 snapshot is the whole pre-existing workforce, not a real hire
  cohort). `hr_tenure_distribution_by_department`'s "5+ years" bucket is
  empty at this history length by construction -- 5 years of history minus
  a day is the maximum observable tenure.
- **`hr_labour_cost_vs_sales_store_ops`** corrects for a scale mismatch:
  `fact_employee_snapshot` is generated at full, unscaled cardinality
  regardless of profile (docs/catalogs/conformed-dimensions.md), but
  `fact_sales_line` is scaled down by the `dev` profile's factor (0.001).
  Comparing them directly gives a nonsensical >1000% ratio; net sales is
  divided by the same documented scale factor before the ratio is computed.
  `dbt_project.yml` gained a `scale_factor` var for this, following the
  existing `history_start`/`history_end` convention of hardcoding the `dev`
  default rather than reading it from the warehouse (nothing in `core`
  records which profile generated it).

### 3. Dashboard (`app/`)

FastAPI + Apache ECharts, three tabs (Headcount & Cost, Turnover, Tenure &
Productivity -- see "Scope adjustment" below for why not four). Every KPI
the semantic layer exposes calls `bramvel_platform.semantic.engine.resolver.resolve()`
directly (ADR-008 / ADR-015): `headcount`, `average_tenure`,
`turnover_rate_pct`. Tenure distribution, cohort survival, and the
store-ops-scoped Labour Cost Ratio % read `mart_hr` / `core` directly, per
`docs/architecture/platform.md` -- the same precedent EATP-009/010/011/012
set.

**One resolver limitation found and routed around, not fixed in place:**
`resolve("headcount", dimensions=["employee.employment_type"], ...)`
returns a wrong number for `employment_type = 'seasonal'` outside
November-December. The semi-additive "latest snapshot" window
(`builder.py`'s `_fact_ctes_for_terms`) picks each dimension group's own
latest `date_key` independently -- correct for an identity dimension (a
store's last-reported inventory should still show even if stale), wrong for
a category with a genuine seasonal gap: it silently returns the last month
that category had *any* data, instead of 0. Verified: querying with
`period_end="2025-01-31"` returned `seasonal=1738` (December 2024's count)
instead of the true 0. This is a design tension in the shared engine
(per-entity staleness vs. per-category snapshot-as-of), not a one-line bug
like the `turnover_rate_pct` fix above, and fixing it risks every other
domain's grouped semi-additive query -- out of this project's scope. Routed
around by reading the employment-type trend from `mart_hr` instead (a plain
`GROUP BY` month, unaffected). Documented in `app/main.py`'s
`headcount_cost()` for whoever touches this next.

### 4. Scope adjustment from the charter

`bramvel_platform/semantic/registry/hr.yaml` (built at EATP-002/003) marks
three catalog metrics `status: blocked` before this project ever started:

| Metric | Why blocked |
|---|---|
| Full-Time Equivalent | No `fte_ratio` column in the source -- only `employment_type` (full_time/part_time/seasonal). Converting that to a ratio would invent a business figure. |
| Voluntary Turnover % | No separation-reason field anywhere in the source. |
| Absenteeism Rate % | No absence or leave source exists in the warehouse at all. |

Sales per FTE is consequently blocked too (it depends on FTE). Per
the hard rule against inventing a business figure or metric, none
of these four are computed. Agreed with Kevin before build (Phase 2): the
dashboard has three tabs instead of the charter's four (no Absenteeism
tab), and Sales per FTE is surfaced as an explicit "not available" KPI card
with its reason, satisfying the charter's acceptance criterion ("Sales per
FTE ... says so") without inventing the number.

## Results

Measured at `dev` scale profile, FY2025 (2025-01-01 to 2025-12-31) unless
noted; as of 2025-12-31.

| | Value |
|---|---|
| Headcount (Dec 2025) | 33,321 |
| Departments | 180 |
| Total monthly labour cost (Dec 2025) | €68.3M |
| Seasonal headcount (Dec 2025) | 1,741 |
| Average tenure | 3.0 years |
| Turnover Rate % (FY2025, annualised) | 24.2% |
| Leavers (FY2025) | 7,716 (1,772 seasonal contract-end, 5,944 other) |
| Labour Cost Ratio % — store operations (FY2025) | 7.2% |
| Sales per FTE | Not available (see above) |

## Acceptance criteria — verified

- [x] **Headcount and FTE are never summed across months** -- every
      headcount figure is a snapshot count (`COUNT(DISTINCT employee_key)`
      at a single month), never a `SUM` across `hr_workforce_by_department_month`
      rows; `kpis.headcount` in `/api/headcount-cost` resolves through the
      governed `headcount` metric, which explicitly refuses to sum a
      semi-additive metric across time (`SemiAdditiveError` in
      `builder.py`). FTE is not computed (blocked, see above), so there is
      no FTE figure to sum incorrectly. Re-asserted in
      `tests/test_app.py::test_headcount_cost_shape`.
- [x] **Turnover is annualised and the period is always stated** --
      `turnover_rate_pct` always applies the `365/period_days`
      annualisation factor; `/api/turnover`'s `period_note` states
      "annualised" and the exact FY2025 dates on every load. Re-asserted in
      `tests/test_app.py::test_turnover_shape`.
- [x] **No metric exposes individual compensation below department-month
      aggregate** -- every mart and endpoint aggregates at department,
      country, cohort or tenure-bucket grain; no `employee_id` /
      `employee_name` ever appears in a payload. Re-asserted in
      `tests/test_app.py` via `_no_individual_identifiers()`, run against
      all three endpoints.
- [x] **Seasonal December inflation is visible and explained** --
      `headcount_trend` in `/api/headcount-cost` shows seasonal headcount
      at 0 from February through October, jumping to 1,775 (November) and
      1,741 (December); `seasonal_note` explains the November-hire/
      January-end cycle. The Turnover tab's leaver-mix chart shows the
      mirror image: 1,738 seasonal contract-end leavers in January, ~0 the
      rest of the year. Re-asserted in
      `tests/test_app.py::test_headcount_cost_shape`.
- [x] **Sales per FTE covers store operations only, and says so** -- FTE is
      blocked (see "Scope adjustment"), so Sales per FTE cannot be
      computed; the Tenure & Productivity tab shows it as `—` with an
      explicit "Not available" note stating the reason. The store-ops-scoped
      Labour Cost Ratio % (a different metric, not blocked) *is* computed
      and explicitly scoped to store operations in its own note.
      Re-asserted in `tests/test_app.py::test_tenure_productivity_shape`.

## Limitations

- **Full-Time Equivalent, Voluntary Turnover % and Absenteeism Rate % are
  not available** -- blocked at the source, not computed, not invented. See
  "Scope adjustment" above.
- **Tenure is left-censored at the 2021-01-01 history start** -- anyone
  employed before then shows a tenure measured from that date, not their
  real (earlier, unknown) hire date. The "5+ years" bucket in the tenure
  distribution is consequently always empty at this history length.
- **Store operations departments do not resolve to an individual store**
  (grouped by country and format, 86 departments across 18
  country×format pairs) -- the org chart and workforce figures go down to
  country, not store, for store operations. Corporate, Distribution Centre
  and Regional Warehouse departments carry no country at all in
  `dim_department`.
- **`resolve()` with a semi-additive metric grouped by a dimension that has
  real population gaps (e.g. `employment_type = 'seasonal'`) returns a
  stale, wrong figure for period-ends inside the gap** -- see "What was
  built" above. Routed around in this project by reading the mart instead;
  not fixed in the shared engine.

## Permanent knowledge (Phase 5)

- `bramvel_platform/semantic/engine/computed.py` -- fixed `turnover_rate_pct`'s
  multi-month leaver undercount. No registry YAML or formula changed.
- `bramvel_platform/semantic/tests/test_turnover_rate_pct.py` -- new
  regression suite (3 tests).
- `bramvel_platform/transform/models/marts/hr/` -- new mart:
  `hr_workforce_by_department_month`, `hr_turnover_by_department_month`,
  `hr_tenure_cohort_survival`, `hr_tenure_distribution_by_department`,
  `hr_labour_cost_vs_sales_store_ops`, `_hr__schema.yml` (33 dbt tests).
- `bramvel_platform/transform/dbt_project.yml` -- added the `marts.hr` →
  `mart_hr` schema mapping and a `scale_factor` var (documented dev-profile
  default, 0.001), used only by `hr_labour_cost_vs_sales_store_ops.sql`.
- No new metric, dimension, fact table or ADR. The `full_time_equivalent`,
  `voluntary_turnover_pct` and `absenteeism_rate_pct` registry entries
  (`bramvel_platform/semantic/registry/hr.yaml`) are unchanged (still
  `blocked`).
