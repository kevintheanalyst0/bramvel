# EATP-003 — Enterprise KPI Catalog

| | |
|---|---|
| Charter | `roadmap/charters/EATP-003.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001 (Done), EATP-002 (Done) |

## Objective

Turn `docs/catalogs/kpi-catalog.md` into a governed system: ownership,
certification status and review date per metric, change history, lineage
from metric to the semantic registry (EATP-002) to the physical warehouse
column, drift detection between the markdown and the registry, and a
browsable web interface. The markdown catalog stays authoritative — this
project never redefines a metric or recomputes one; EATP-002 already does
that.

## How to run

```bash
cd ~/bramvel
uv sync
# Requires the dev warehouse (EATP-001) and semantic registry (EATP-002) —
# see their READMEs if not already built; this project only reads both.

# Drift report: compares docs/catalogs/kpi-catalog.md against
# bramvel_platform/semantic/registry/*.yaml
PYTHONPATH=projects/EATP-003/src uv run python -m eatp003.cli drift

# Regenerate default governance records for any metric missing one — never
# overwrites an existing owner/certification/history
PYTHONPATH=projects/EATP-003/src uv run python -m eatp003.cli bootstrap-governance

# Browsable catalog (FastAPI + static UI at http://localhost:8003/)
uv run uvicorn app.main:app --app-dir projects/EATP-003 --port 8003

# Tests
uv run pytest projects/EATP-003 -q
```

### API

| Endpoint | Purpose |
|---|---|
| `GET /api/facets` | Every domain, owner and certification status currently in the catalog — for building filter UIs. |
| `GET /api/metrics?q=&domain=&owner=&certification_status=` | Search/filter across all 70 metrics. |
| `GET /api/metrics/{name}` | One metric's full record: formula, grain, notes, owner, certification, review date, change history and lineage. |

## Results

Measured against `docs/catalogs/kpi-catalog.md` (70 rows) and the semantic
registry EATP-002 built (also 70 entries):

- **70/70 metrics** parsed from the markdown, matched 1:1 to a registry entry
  by (domain, display name) — no coverage gap in either direction.
- **70/70 metrics** have an owner, certification status and review date in
  `src/eatp003/data/governance.yaml`: **57 certified** (available in the
  registry, per EATP-002's own verification against hand-written SQL),
  **13 blocked** (not implementable from what EATP-001 built — same 13
  EATP-002 already documented, certification cannot outrun implementation).
- **70/70 metrics** resolve a lineage: every certified metric traces to at
  least one physical `fact_*`/`dim_*` column; every blocked metric reports
  that plainly (no implementation to trace a column to) instead of a
  fabricated empty-but-"resolved" result.
- **11 formula-level drift findings** on the real, unmodified corpus (see
  "Reading the drift report" below) — genuine, pre-existing differences
  between the catalog's human-readable formula and the registry's actual SQL
  (e.g. Purchase Orders' catalog formula names a column, `purchase_order_id`,
  that doesn't exist anywhere in the warehouse; the registry uses
  `po_number`). **Zero** coverage drift (missing/orphan metrics).
- 46 automated tests, all passing (`uv run pytest projects/EATP-003 -q`).

## Reading the drift report

`eatp003.cli drift` runs two independent checks:

- **Coverage** — every catalog row must match exactly one registry entry
  (same domain, same display name) and vice versa. A metric documented but
  never implemented, or implemented but no longer documented, is drift. None
  found on the current corpus.
- **Formula** — the catalog's Formula cell and the registry's SQL must
  reference the same physical columns. The two are written in different
  vocabularies (business language like "Net Sales - Cost of Goods Sold" vs.
  raw SQL like `SUM(net_sales_amount_eur)`), so the checker expands the
  catalog's formula by substituting any other metric name it references with
  *that* metric's own catalog formula, recursively, down to raw SQL — then
  checks that every column-like token in the expanded catalog formula
  appears somewhere in the registry's actual implementation. Computed
  metrics (no declarative SQL, a Python function instead) are checked by
  normalized substring containment against the registry's own `notes` field,
  which is written as the catalog's formula text plus implementation detail.

A finding is not automatically a bug to fix. Several of the 11 are
differences EATP-002 already found, understood and documented in its own
registry notes (e.g. `fact_shipment` has no natural shipment id, so
`shipments` counts `leg_number = 1` rows instead of `COUNT(DISTINCT
shipment_id)`). The report surfacing them again isn't a regression — it's
the drift checker doing its job on a real corpus instead of one tuned to
look clean. Whether a finding needs the *catalog* corrected, the *registry*
corrected, or is an accepted, permanent simplification is a call for
whoever owns that metric (see `data/governance.yaml`), not something this
project resolves on its own — EATP-003's charter puts changing metric
definitions out of scope.

## Design decisions

- **Governance data lives in `src/eatp003/data/governance.yaml`, keyed by
  the semantic registry's metric `name`** — neither the markdown catalog nor
  the registry names a per-metric owner or certification workflow, so this
  is new data, not a duplicate of an existing source of truth. Owner is
  assigned from the metric's domain to the business unit that owns it
  (`docs/catalogs/glossary.md`'s Commercial / Operations / Supply Chain /
  Finance / HR list — no document names a more specific owner).
  Certification mirrors the registry's own available/blocked split: a
  metric the warehouse cannot compute cannot be certified. `bootstrap()` is
  idempotent — it fills in a default record for any metric missing one but
  never touches an existing record, so a manually edited owner or a
  re-certification survives being re-run after a new metric is added
  upstream.
- **Lineage for `computed`-type metrics is extracted from their Python
  source, not hand-documented** — these ~17 metrics (period-over-period
  comparisons, snapshot diffs, top-N concentration) have no declarative
  registry terms to read a column off. `src/eatp003/lineage.py` extracts
  every `core.<table>` mention and column-like token from the function's own
  string literals (recursing into any private helper it calls, since several
  computed functions hold no SQL of their own and simply delegate), and
  attributes each column to the table it's actually near — not to every
  table the function happens to touch, which an earlier version of this did
  and produced actively wrong results (e.g. claiming `fact_gl_entry` had a
  `net_sales_amount_eur` column). This is still an approximation, not a real
  SQL parser — see the module's own docstring for its known noise (a CTE
  alias that happens to look like a column name can still be swept up).
- **The drift checker's formula comparison is a token subset check, not
  string equality** — comparing the catalog's business-language formula
  against the registry's SQL byte-for-byte would flag nearly every metric
  as "drifted" (they're written in different vocabularies by design). The
  chosen check still catches every real, present naming mismatch in the
  corpus (`tests/test_drift.py` locks two of them in as regression tests)
  while tolerating the registry being more specific than the catalog (e.g. a
  real `date_diff` where the catalog just says "receipt_date - order_date").
- **`EATP-003` is not a valid Python identifier** (the hyphen), so this
  project's code can't hang off a dotted `projects.EATP-003...` import path
  the way `bramvel_platform` does. `src/` holds one inner package,
  `eatp003` — a name unique across the whole 26-project program, unlike the
  generic `src`/`tests`/`app` directory names the methodology mandates every
  project use, which would collide across projects in the single pytest
  session `testpaths = ["bramvel_platform", "projects"]` runs. `conftest.py`
  puts only `src/` on `sys.path`; `app/main.py` inserts its own two path
  entries directly (repo root + `src/`) so it works whether launched via
  `--app-dir` or from the repo root. `app/main.py`'s own package is
  deliberately left off `sys.path` anywhere (every future EATP project's
  FastAPI app will also be a plain `app/`) — `tests/test_app.py` loads it by
  file path instead.
- **No Power BI deliverable** — unlike the BI-category projects,
  `docs/governance/visualization-guide.md` specifies this project as "no
  charts... a modern enterprise catalog" with its own web interface, not a
  `.pbix` report; `docs/governance/stack.md`'s FastAPI + the platform's own
  `platform/design/tokens.css` (imported, not copied, per
  `docs/governance/design-system.md`) covers it without a new technology.

## Limitations

- The formula-drift check works at the level of column/table references,
  not full arithmetic equivalence — it would not catch, for example, a
  registry expression that used the right columns in a subtly wrong
  operation. That level of verification is EATP-002's own test suite's job
  (`test_gross_margin_grain.py` and friends already check several metrics
  against independent hand-written SQL); this project checks that the two
  *sources of truth* agree on what they're pointing at, not that either is
  arithmetically correct in isolation.
- Lineage for `computed` metrics can occasionally attribute a CTE alias or
  local variable name that happens to contain an underscore to a table as if
  it were a real column (see `lineage.py`'s own docstring) — there is no
  real SQL parser backing this, by design (out of scope for a governance
  catalog; EATP-007's Data Lineage Framework is the eventual home for
  rigorous, program-wide lineage).
- "Frequency" (named in `docs/governance/visualization-guide.md`'s mapping
  for this project) is shown as the metric's `grain` — no metric has a
  scheduled refresh cadence yet; EATP-001 has no orchestration in place
  (Prefect is introduced only when a project needs scheduling, per
  `docs/governance/stack.md`), so there is no real "frequency" figure to
  show instead.
