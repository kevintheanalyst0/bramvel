# EATP-023 — Executive AI Assistant

| | |
|---|---|
| Charter | `roadmap/charters/EATP-023.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-014 (Done), EATP-022 (Done) |

## Objective

A proactive assistant for the executive committee: a briefing per role (CEO,
CFO, CCO, COO, CSCO) that states what changed, flags what is statistically
unusual, decomposes the move into the dimensions that drove it, and
prioritises what actually merits attention — never a prediction, never a
recommendation that commits to an action, never a real-time alert (all three
explicitly out of scope per the charter).

## How to run

```bash
cd ~/bramvel
uv sync
# Requires the dev warehouse EATP-001 builds — see its README if not already built.

# Anomaly detector evaluation (labelled synthetic sample, no warehouse needed)
uv run python projects/EATP-023/evals/run_anomaly_eval.py

# Interface
uv run uvicorn app.main:app --reload --app-dir projects/EATP-023 --port 8023
# open http://localhost:8023

# Tests (this project only — a bare repo-root `pytest -q` fails at collection
# for pre-existing reasons unrelated to this project, same note as every
# other EATP-0XX project's own README)
uv run pytest projects/EATP-023 -q

# Regression tests for the two shared-code bugs this project found and fixed
uv run pytest bramvel_platform/semantic -q
```

Set `ANTHROPIC_API_KEY` to enable live narrative prose (Claude Haiku); leave
it unset and the app narrates with the deterministic template — in both
cases every number is computed live from the semantic layer whenever the
warehouse is available. See "Design decisions" for exactly what the key
does and does not control.

## Architecture

```text
role + as-of date
   -> src/briefing/generator.generate_briefing()
        - src/briefing/roles.py            per-role headline metrics,
                                            decomposition target, direction
        - semantic engine (EATP-002)       bramvel_platform.semantic.engine
                                            .resolver.resolve() -- current
                                            and prior period, per metric
        - src/anomaly/detector.py          MAD/z-score vs. trailing history
        - src/explain/decompose.py         additive variance decomposition
        - prioritisation                   risk/opportunity/watch, ranked
   -> src/briefing/narrative.py            deterministic template prose
      (or src/briefing/llm.py)             (or Haiku, validated against
                                            the facts, if ANTHROPIC_API_KEY)
   -> src/briefing/serialize.py            one JSON shape for both the
                                            live API and the scenario library
   -> app/                                 briefing-style page (not chat):
                                            headline KPIs, "where it
                                            happened" chart, "worth
                                            attention" list
```

## Design decisions

- **Reuses EATP-014's five executive roles and headline metric sets**
  (`projects/EATP-014/docs/metric-map.md`) rather than inventing a new
  split, so a CFO reading this briefing recognises the same numbers as the
  Executive Dashboard. Each role's decomposition target is always one of
  its own five headline metrics, never a sixth number introduced only for
  the breakdown.
- **Weekly cadence, not daily or monthly, with one deliberate exception.**
  `fact_inventory_snapshot` lands on the Sunday of every ISO week (verified
  against the built `dev` warehouse), so a Monday-Sunday window is exactly
  one snapshot — the same grain EATP-009/014 already report inventory at.
  Daily would be noise for a "what changed" briefing; monthly collides with
  `docs/domains/finance.md`'s "close takes six working days." The
  exception: `operating_expenses`, `ebitda`, `ebitda_margin_pct` and
  `days_payable_outstanding` are evaluated over the last complete
  **calendar month** instead — `fact_gl_entry` posts OPEX exactly once per
  month, on the last day (verified: 12 distinct OPEX dates in 2025, one per
  month), so a weekly window would show these as zero/undefined every week
  but one. Found while building this project; see the bug-fix note below.
- **Two shared-code bugs found and fixed** in
  `bramvel_platform/semantic/engine/computed.py` (their own commit, with
  regression tests in `bramvel_platform/semantic/tests/`), the same
  found-while-building precedent as EATP-012/013/014/022:
  - `ebitda_margin_pct` raised `TypeError` for any period with no OPEX
    posting (i.e. almost every week) — `ebitda()`'s own SQL correctly
    returns `NULL`, but the division wasn't guarded. Now returns `None`
    cleanly.
  - `days_payable_outstanding` multiplied by 365 without first annualising
    its own COGS term to 365 days, unlike `inventory_turnover`'s identical
    ratio (which does, explicitly, per the catalog's "annualise by scaling
    to 365 days" note). Correct only when the queried period happened to be
    exactly 365 days — invisible to EATP-011/014, which only ever query a
    full fiscal year. At a monthly grain the bug inflated the figure ~8.8x
    (FY2025 = 136 days; December 2025 alone returned 1,198 days before the
    fix, ~102 days after).
- **Anomaly detection: MAD-based ("modified") z-score, threshold 3.5**
  (Iglewicz & Hoaglin's standard default), over a trailing 12-period
  history per metric, in each metric's own cadence. Robust to the one bad
  week/month it is trying to detect, unlike a plain mean/stddev z-score.
  `src/anomaly/detector.py`. Fewer than 8 clean history points never
  triggers a flag — not enough evidence yet, the same conservative stance
  EATP-022's follow-up carry-over takes.
- **Stated false positive rate, on a synthetic labelled sample.** No real
  incident log exists to label against (synthetic warehouse, no anomaly
  calendar in `docs/business/parameters.md`), so `src/anomaly/evaluate.py`
  generates business-shaped weekly series (trend + noise) with deliberately
  injected shocks at known indices, labels exactly those weeks, and scores
  the detector against them. Seeded (`numpy.random.Generator`,
  `docs/governance/stack.md`'s approved pattern), reproducible with
  `uv run python projects/EATP-023/evals/run_anomaly_eval.py`:
  **200 series, 3,600 scored weekly points — 2.5% false positive rate,
  82.7% recall, 73.8% precision** at the default threshold.
- **Variance decomposition only for additive ("base"-type) metrics.**
  `src/explain/decompose.py` refuses a ratio metric outright
  (`NotDecomposableError`) rather than inventing a rate/mix allocation not
  in `docs/catalogs/kpi-catalog.md` — Gross Margin % moving is a blend of a
  Net Sales change and a COGS change, and no single per-dimension "share of
  the ratio's movement" sums back to the total without a method the catalog
  doesn't define. Verified, not assumed: `tests/test_decompose.py` checks
  every role's actual decomposition target sums to the total delta against
  the built warehouse, plus an independent cross-check against a plain
  ungrouped `resolve()` call.
- **A rate metric's own change is shown in percentage points, never a
  relative percent.** `formatting.format_headline_change` branches on the
  metric's own format: Like-for-Like Sales % moving from -14.0% to +1.8% is
  a genuine +15.8-point recovery; its *relative* change (`delta / prior`)
  computes to a nonsensical "-112.9%" (dividing by a negative prior value)
  — a real bug found while building this project's narrative and fixed
  before it ever reached prioritisation, which had been ranking that
  artifact above every real move (see `roles.py`/`generator.py`'s
  `_priority_score` docstring).
- **Prioritisation is a flat anomaly bonus, not a multiplier.** An anomaly
  is unusual *relative to its own trailing history*, which can have very
  low variance — Operating Expenses stepping from one tight monthly
  plateau to a new one shows a ~0.0% week-over-week move yet is still a
  genuine, flaggable step change (see the CFO screenshot below). Scoring it
  `magnitude x 2` would still rank it last; a flat `+0.2` bonus surfaces it
  regardless of how small the raw move is.
- **Live narrative is validated against the facts it was given, in code,
  not just asked of the model.** `src/briefing/llm.py`'s
  `validate_against_facts` re-extracts every numeric token Claude Haiku's
  output contains and rejects the response (falling back to the
  deterministic template) if any of them doesn't match a number the
  briefing actually computed, within a small rounding tolerance. The model
  never sees raw warehouse data and never computes a number — it only
  rephrases the same facts `narrative.py`'s template already used.
- **Demo mode serves the scenario library; the underlying numbers are
  always live when a warehouse is available**, the same interpretation
  EATP-022 established for the identical charter wording: `ANTHROPIC_API_KEY`
  controls only which engine writes the narrative *prose* (template vs.
  Haiku), never the KPI/anomaly/decomposition numbers, which always call
  `resolve()` directly regardless of mode. `/api/scenarios` +
  `/api/scenario/{role}/{index}` separately expose the 10 pre-authored
  briefings in `data/scenarios.json` as clickable chips, and are also the
  app's fallback when no warehouse is built at all
  (`/api/briefing/{role}` returns a 503 only if neither a warehouse nor a
  matching scenario exists).
- **The two "notable week" scenarios per role are data-driven, not
  fabricated**: `data/scenarios.json` was built by scanning the last 20
  ISO weeks per role and keeping whichever one flagged the most headline
  anomalies, alongside the current week. The CSCO example that survived
  this scan (week of 2025-10-27, Inventory Turnover +169%, Inventory Value
  -62%, all five headline metrics flagged) is a genuine artifact of the
  synthetic warehouse at this scale profile, not an invented "interesting"
  example.

## Anomaly detection results

Reproducible with `uv run python projects/EATP-023/evals/run_anomaly_eval.py`:

| | Value |
|---|---|
| Series | 200 |
| Weekly points scored | 3,600 |
| False positive rate | 2.5% |
| Recall | 82.7% |
| Precision | 73.8% |

## Capabilities

- One briefing per executive role, each with its own headline metrics,
  decomposition target and remit — not the same document five times.
- Every headline KPI: current value, prior-period value, change (points for
  a rate metric, relative % otherwise), and an anomaly flag with its own
  modified z-score.
- "Where it happened": the decomposition target's move broken into its
  dimension's contributions, sorted by magnitude, each with a share of the
  total delta — verified to sum back to the total.
- "Worth attention": headline metrics ranked by a priority score
  (magnitude + an anomaly bonus), classified risk/opportunity/watch from
  the metric's own stated direction.
- A pre-authored scenario library (10 briefings, `data/scenarios.json`) —
  works fully offline, `Demo mode` clearly indicated in the interface.
- Live narrative via `claude-haiku-4-5` when `ANTHROPIC_API_KEY` is set,
  validated against the underlying facts before being shown; falls back to
  the deterministic template on any validation failure or API error.

## Limitations

- **Prioritisation direction (`higher_is_better` / `lower_is_better` /
  `neutral`) is a simplification per metric** (`roles.py`), not
  context-aware — e.g. Inventory Turnover too high can itself signal
  stockout risk. A headline flag needs *a* default; this is it, documented
  once rather than re-litigated per metric.
- **Decomposition is limited to one dimension per role's one additive
  target metric** — a genuinely multi-dimensional driver (e.g. a country
  *and* category interaction) is not surfaced. Scoped this way because the
  charter's own acceptance criterion asks for dimensions that "sum back to
  the total variance," which a single-dimension additive split satisfies
  cleanly; a second dimension would require either a much larger breakdown
  table or an allocation method not in the kpi-catalog.
- **The anomaly false positive rate is measured on a synthetic labelled
  sample**, not a real historical incident log (none exists for this
  warehouse) — see "Design decisions" above for why, and treat the stated
  2.5%/82.7% as "what this detector costs on business-shaped data," not a
  guarantee about this specific warehouse's real anomaly rate.
- **Mobile layout is usable but not polished**: the sidebar collapses and
  KPI cards reflow to two columns, but the decomposition chart's x-axis
  labels can crowd at narrow widths. Not chased further — the charter has
  no mobile acceptance criterion for this project (unlike EATP-014).

## Deliverables

| Path | What |
|---|---|
| `src/briefing/` | Role definitions, briefing generation/orchestration, narrative (template + live), serialization |
| `src/anomaly/` | MAD/z-score detector + labelled-sample evaluation |
| `src/explain/` | Additive variance decomposition |
| `app/` | Briefing-style interface: role tabs, headline KPIs, decomposition chart, worth-attention list |
| `evals/run_anomaly_eval.py` | Reproduces the stated false positive rate / recall |
| `data/scenarios.json` | 10 pre-authored example briefings (2 per role: current week + data-driven notable week) |
| `tests/` | 52 tests: detector, evaluation determinism, decomposition (against the built warehouse), generator (all 5 roles, both cadences), narrative/formatting, live-narrative validation, API smoke tests |

## Acceptance criteria — verified

- [x] **Briefings contain only numbers sourced from the semantic layer** —
      every headline value is a direct `resolve()` call
      (`tests/test_app.py::test_briefing_endpoint_headline_values_are_only_from_the_semantic_layer`
      re-fetches each one independently and compares); the live narrative
      path additionally validates every number the model writes against
      those same facts before showing it (`src/briefing/llm.py`).
- [x] **Variance explanation decomposes into dimensions that sum back to
      the total variance** — `src/explain/decompose.py`, verified for
      every role's actual decomposition target against the built warehouse
      (`tests/test_decompose.py`), not just asserted from the
      implementation.
- [x] **Anomaly detection has a stated false positive rate on a labelled
      sample** — 2.5% FPR / 82.7% recall on a 200-series, 3,600-point
      synthetic labelled sample (see "Anomaly detection results").
- [x] **Briefings are under one page and lead with what changed** — the
      narrative's first sentence is always the highest-priority mover
      (`narrative.build_narrative`); the interface's "what changed" card
      leads the page, before any KPI grid.
- [x] **Each executive role receives content relevant to their remit, not
      the same document** — five distinct headline metric sets and
      decomposition targets (`roles.py`), reusing EATP-014's own role
      split.
- [x] **Funciona completamente sin ANTHROPIC_API_KEY configurada,
      sirviendo del scenario library, con el modo demo indicado
      claramente en la interfaz** — `/api/meta`'s `mode` field and the
      header's "Demo mode"/"Live" pill; `/api/scenarios` +
      `/api/scenario/{role}/{index}` serve the pre-authored library
      directly, and it is the fallback whenever no warehouse is available;
      no code path imports `anthropic` unless `ANTHROPIC_API_KEY` is set.
- [x] **Si se configura ANTHROPIC_API_KEY, responde en vivo usando el
      modelo mas pequeño que resuelva bien la tarea** — `src/briefing/llm.py`
      uses `claude-haiku-4-5`, per `docs/governance/stack.md`.

## Nothing else changed permanently, except two shared bug fixes

No new metric, dimension, fact table, business term or architectural
decision was introduced by this project's own scope — it consumes the
existing semantic layer and EATP-014's existing role split only. Two
pre-existing bugs in shared code were fixed as part of building it (see
"Design decisions" above): `bramvel_platform/semantic/engine/computed.py`'s
`ebitda_margin_pct` (crash on a no-OPEX period) and
`days_payable_outstanding` (missing COGS annualisation) — each covered by
regression tests in `bramvel_platform/semantic/tests/test_finance_computed_grain_bugs.py`.
