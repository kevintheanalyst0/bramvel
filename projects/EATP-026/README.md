# EATP-026 — AI-Assisted Decision Support

| | |
|---|---|
| Charter | `roadmap/charters/EATP-026.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-019 (Done), EATP-020 (Done), EATP-022 (Done) |
| Blocks | — |

## Objective

The capstone scenario tool: pose a business decision -- a price change, a
promotion, a service-level target, an assortment cut -- and see its
simulated consequences chained across EATP-020's pricing/elasticity models
and EATP-019's inventory/replenishment models, with the uncertainty each
upstream model already estimates carried all the way through to the output.

## How to run

```bash
cd ~/bramvel
uv sync
# Requires the dev warehouse (EATP-001) plus mart_pricing.* (EATP-020) and
# mart_inventory.replenishment_policy (EATP-019) already built -- see their
# own READMEs if not already built.

# Rebuild the pre-authored scenario library (data/scenarios.json)
uv run python projects/EATP-026/src/build_scenario_library.py

# Interface
uv run uvicorn app.main:app --reload --app-dir projects/EATP-026 --port 8026
# open http://localhost:8026

# Tests (this project only -- a bare repo-root `pytest -q` fails during
# collection for pre-existing reasons unrelated to this project, same note
# as EATP-022/024's own READMEs)
uv run pytest projects/EATP-026 -q
```

Set `ANTHROPIC_API_KEY` to enable live mode (Claude Haiku parses free-text
scenarios and writes the explanation); leave it unset and the interface
runs entirely on the deterministic rule-based parser, the deterministic
template explanation, and the pre-authored scenario library -- no external
call, no cost. The structured scenario builder (dropdowns + slider) always
computes live, in-process, in both modes -- the simulation math itself never
depends on an API key, only the natural-language layer does.

## Architecture

```text
Scenario builder (category, lever)          Free-text description (ES/EN)
        |                                              |
        |                                   demo: rule-based keyword/regex
        |                                   live: Claude Haiku, forced tool
        |                                   call, enums = governed catalog
        |                                              |
        |                                   resolved -> same path as builder
        |                                   unresolved -> nearest match in
        |                                   data/scenarios.json (the
        |                                   pre-authored library) or a
        |                                   clarification message
        v                                              v
              src/simulate/chain.run_scenario()
                       |
     +-----------------+------------------+-------------------+
     v                 v                  v                   v
price_change.py   promotion.py    service_level.py     assortment.py
     |                 |                  |                   |
mart_pricing.*    mart_pricing.*   mart_inventory.       core.fact_sales_line
(EATP-020)        (EATP-020)       replenishment_policy  + replenishment_policy
     |                 |           (EATP-019)                 |
     +-----------------+------------------+-------------------+
                       v
              ScenarioResult (ranged KPIs, ranked sensitivity,
              confidence, recommendation, trace, limitations)
                       |
          demo: explain_template.py (deterministic ES/EN)
          live: explain_llm.py (Claude Haiku, grounded in the
                result's own numbers, falls back to template on failure)
                       |
                     app/  (KPI cards, range chart, tornado chart,
                            confidence pill, explanation, trace, banner)
```

## Method

Every chain reuses an upstream model's own formula or estimate -- never a
newly invented one (`docs/business/parameters.md` hard rule 5) -- reading
from `mart_pricing.*` / `mart_inventory.replenishment_policy`, never from
the sibling projects' own `outputs/` files (`docs/architecture/platform.md`:
"Consumers read `core` and `mart_*` only"). `src/simulate/formulas.py`
re-implements the small set of formulas each chain needs (constant-
elasticity demand response, King's safety stock, periodic-review
simulation) rather than importing EATP-019/020's own `src/` packages
directly, keeping every project's `src/` self-contained; the mart is the
integration contract between projects, not another project's Python
package.

- **Price change** -- `mart_pricing.elasticity_by_category`'s beta_price and
  its 95% CI (only the 6 categories with a plausible negative point
  estimate are simulated, same scope EATP-020's own README documents) drive
  a margin range at the requested price change; the same quantity ratio
  scales `mart_inventory.replenishment_policy`'s demand mean/std to
  recompute safety stock, and a Monte Carlo periodic-review simulation
  measures the *transitional* stockout risk of leaving the current policy
  un-retuned.
- **Promotion** -- `mart_pricing.promotional_lift`'s measured uplift (Welch's
  t-test, 95% CI) and `promotion_scoring`'s ROI decomposition are prorated
  from their annual, ~14%-promotional-share basis to the requested campaign
  length; the same uplift ratio drives a Monte Carlo simulation of whether
  current safety stock survives the promotional window.
- **Service level** -- `mart_inventory.replenishment_policy`'s King's-formula
  inputs are recomputed at the requested target (uniformly across the
  category, overriding each SKU-store's current ABC-based target); a paired
  Monte Carlo simulation compares achieved service level under the old vs.
  the new order-up-to level on the same synthetic demand draws.
  Low/high on the inventory-value KPI come from evaluating the formula at
  the weekly demand mean +/- one measured standard deviation.
- **Assortment** -- the category's bottom-N SKUs by trailing-year revenue
  are the candidates; since no substitution-recapture rate exists anywhere
  in `docs/business/parameters.md` or `docs/catalogs/`, revenue/margin at
  risk are presented as the honest structural bounds \[0% recaptured, 100%
  recaptured\] rather than a fabricated point estimate. Freed inventory
  capital nets the removed SKUs' own reorder-point value against the extra
  safety stock the remaining category would need if all of that demand
  transferred to it.

Every `ScenarioResult` carries a `trace` (the exact mart/formula chain that
produced it), a `sensitivity` list (each scenario's own key assumptions,
perturbed one at a time over their own measured dispersion, ranked by
induced EUR swing -- never a made-up sensitivity range), and a `confidence`
level derived from the upstream estimate's own diagnostics (p-value,
plausibility, or how far a requested target sits from what EATP-019's own
ABC-class targets already validate).

## Design decisions

- **Category grain.** The four scenario types share one grain (12 retail
  categories) since that is where EATP-020's elasticity/promotion models
  live; the inventory chain aggregates `mart_inventory.replenishment_policy`
  up from SKU-store to category. Fresh Food has no inventory chain
  (excluded from that mart -- cross-docked, no warehouse-held position) but
  still gets a price/promotion/assortment result on the sales side, with the
  gap stated explicitly in `limitations`, not silently dropped.
- **Monte Carlo, not a single deterministic run.** Every stockout-risk KPI
  is the mean (or a percentile band) over repeated synthetic demand draws,
  not one simulated year -- the acceptance criterion "trade-offs presented
  as ranges, never single deterministic numbers" extends to the simulation
  method itself, not just to upstream confidence intervals.
- **Demo/live split mirrors EATP-022, not EATP-025.** EATP-026 depends on
  EATP-022, not on EATP-025 (whose charter scopes it to offline-only), and
  the objective explicitly wants an interactive "pose a decision" tool --
  so the deterministic chain computes live for *any* valid scenario in both
  modes; only the free-text *understanding* layer and the prose
  *explanation* layer are gated by `ANTHROPIC_API_KEY`, same split as
  EATP-022's rule-based/Haiku engines.

## Limitations

- Dev-scale figures throughout (`docs/business/parameters.md`'s scaling
  rule) -- never comparable to the EUR 8.4B full-scale narrative.
- Price-change scenarios only cover the 6 categories with a statistically
  plausible negative elasticity; the tool declines the other 6 rather than
  simulate a demand response EATP-020 itself found unreliable.
- Promotion margin is prorated from the network's historical ~14%
  promotional-line share, not an independently modeled campaign intensity.
- Assortment's substitution-recapture rate is structurally unresolved at
  this warehouse -- reported as a bound, not a point.
- No claim of causal inference beyond what each upstream model already
  supports (out of scope per the charter); every number is a simulation of
  what the models imply under stated assumptions, not a forecast.

## Testing

`tests/` covers the pure math in `simulate/formulas.py`, the free-text
matching in `scenario/catalog.py` and `parser_rule_based.py` (no warehouse
needed), each of the four chains and the `chain.py` dispatcher, and the
FastAPI app's endpoints -- gated by the `marts_built` fixture where a live
warehouse is required, matching EATP-019/020's own `tests/conftest.py`
pattern.
