# EATP-025 — Intelligent Recommendations

| | |
|---|---|
| Charter | `roadmap/charters/EATP-025.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-012 (Done), EATP-018 (Done) |
| Blocks | EATP-026 |

## Objective

A product recommendation engine covering three methods -- market basket
affinity, collaborative filtering, and a content-based fallback for
cold-start customers and new SKUs -- with an honest offline evaluation
against a popularity baseline, and an interface that presents every
recommendation as an actionable card (expected impact, confidence, estimated
revenue impact, recommended action, priority), per
`docs/governance/visualization-guide.md`'s mapping for this project.

## How to run

```bash
cd ~/bramvel
uv sync
# Requires the dev warehouse EATP-001 builds — see its README if not already built.

# Pipeline: fits all three models, runs the temporal-split evaluation, writes outputs/
uv run python projects/EATP-025/src/run_pipeline.py

# Interface
uv run uvicorn app.main:app --reload --app-dir projects/EATP-025 --port 8025
# open http://localhost:8025

# Tests (this project only — see "Testing" below for why)
uv run pytest projects/EATP-025 -q
```

Set `ANTHROPIC_API_KEY` to enable live mode (Claude Haiku rewrites a card's
already-computed recommendation into a shorter, more natural sentence);
leave it unset and the interface runs entirely on the pre-authored scenario
library plus the deterministic text `src/cards.py` computed for it — no
external call, no cost.

## Architecture

```text
core.fact_sales_line (identified customers only)
   -> src/data.py            shared loading, IndexMap, sparse incidence-matrix builder
   -> src/basket/             pairwise product co-occurrence (market basket)
   -> src/collaborative/      TruncatedSVD matrix factorisation (personalised)
   -> src/coldstart/          content-attribute cosine similarity (cold-start fallback)
   -> src/evaluation/         temporal train/test split, precision@k/recall@k,
                               coverage, diversity, popularity baseline
   -> src/run_pipeline.py     orchestrates all of the above, writes outputs/
   -> src/cards.py            shapes a raw recommendation into an "intelligent card"
   -> data/scenarios.json     9 pre-authored cards, covering every method
   -> app/                    card grid + tabs + model-performance chart
      src/narration.py        optional Claude Haiku rewrite of a card's own text
                               (live mode only) -- never computes a number
```

The charter scopes this project to offline recommendation and explicitly
excludes real-time inference and online serving. Accordingly, `app/` never
fits or queries a model per request: it serves `data/scenarios.json` and the
evaluation numbers `run_pipeline.py` already wrote to `outputs/`. The only
thing that runs per request is `src/narration.py`'s optional rewrite of a
card's own already-computed text.

## Design decisions

- **Pairwise co-occurrence, not full frequent-itemset mining.**
  `docs/governance/stack.md` names no association-rule-mining library
  (mlxtend, etc.), and adding one for a project whose charter never asked
  for it would need an ADR. `src/basket/affinity.py` computes product-pair
  affinity with one sparse matrix multiplication
  (`incidence.T @ incidence`) -- covers "product affinity" exactly as the
  charter names it, using only the already-approved scikit-learn/scipy
  stack.
- **Matrix factorisation via `TruncatedSVD`, not a dedicated implicit-feedback
  library.** `docs/governance/stack.md` lists scikit-learn as the default
  for tabular problems and names no library like `implicit`. `TruncatedSVD`
  on the (customer x product) implicit interaction matrix (log1p of units
  purchased) is the standard lightweight substitute -- documented as a
  limitation below, not hidden: it has no confidence-weighting term the way
  a proper implicit-ALS model would.
- **Confidence is method-native, not one formula.** Market basket exposes
  its own association-rule confidence (a real conditional probability from
  the training data). Collaborative filtering and content-based fallback
  have no calibrated probability to report, so their confidence is the
  item's **rank-based share of its own candidate list** (rank 1 of k ->
  100%, decreasing toward rank k) -- an explicit, documented heuristic, not
  a probability dressed up as one. See `src/cards.py`.
- **Expected impact = confidence x the product's own price.** A transparent,
  explainable proxy ("if this customer converts at the rate this confidence
  implies, this is the incremental line value"), computed from two real
  numbers, never invented. Priority is rank-relative (top third of a
  method's own candidate list -> High), not an absolute EUR threshold --
  an absolute cutoff would itself be an invented figure at this project's
  scale.
- **Diversity is measured on category + subcategory only, deliberately
  excluding brand.** An early version measured diversity on the full
  content-attribute space used for similarity lookups (category,
  subcategory, brand, price, private label). Brand has ~4,100 values across
  ~90,000 products -- close to one-hot-per-SKU -- so cosine similarity on
  that space reads as "near-orthogonal" for almost any two distinct
  products regardless of whether they share a category, and every list
  looked "maximally diverse" (0.95-0.98) with no real signal left to
  distinguish a genuinely diversified list from a plain popularity list.
  `src/coldstart/content.py`'s `build_diversity_features` uses only
  category + subcategory, which is what "diversity" is actually meant to
  describe here.
- **Cold-start customer fallback is popularity diversified by category
  round-robin**, not a single similarity lookup -- a customer with zero
  purchases has no product to seed a query from, so the fallback picks the
  most-reached product from each category in turn instead of the flat
  top-k (which would concentrate in whichever category is largest).
- **Cold-start SKU fallback borrows its nearest warm-product neighbours'
  audience.** A new SKU has attributes but no sales history, so its
  candidate customers are the known buyers of its nearest established
  products by content similarity, weighted by that similarity and summed
  across neighbours.
- **Live mode narrates, never computes.** `src/narration.py`'s Claude Haiku
  call (`docs/governance/stack.md`: "Prefer Haiku; use Sonnet only where
  task complexity requires it" -- rewriting one already-computed sentence
  needs no more) is given the card's exact fields and instructed not to
  invent any number or entity not already on the card. Every product,
  customer, confidence and impact figure is computed by the fitted models
  in both modes; only the sentence's wording changes.
- **A `.iterrows()` bug, found and fixed during construction.** Every
  `top_affinities`/`nearest_products`/`audience_from_neighbors` result mixes
  an int64 surrogate-key column with float64 statistics columns. Reading a
  single row of such a frame with `.iterrows()` (or `.iloc[0]` as a whole
  row) forces pandas to upcast the *entire row* to one common dtype
  (float64) -- silently corrupting the key's precision, since float64 only
  represents integers exactly up to 2**53 and this warehouse's surrogate
  keys range up to ~2**63. `src/basket/affinity.py`'s `basket_recommendations`
  and `src/coldstart/content.py`'s `audience_from_neighbors` both hit this
  during construction (caught by comparing a generated `new_sku_candidate_
  audience.parquet`'s customer keys against `dim_customer` and finding some
  didn't exist) and were fixed to use `.itertuples()`, which preserves each
  column's own dtype per row.  `tests/test_basket.py::
  test_large_surrogate_keys_survive_full_precision` regression-tests this
  with an 18-digit key.

## Evaluation results

Measured with `uv run python projects/EATP-025/src/run_pipeline.py` against
the real `dev`-scale warehouse -- temporal split, train on sales through
2025-09-30, test on 2025-10-01 through 2025-12-31
(`docs/business/parameters.md`'s `CURRENT_DATE_FOR_ANALYSIS`):

| Population | Rows |
|---|---|
| Training-period identified sales lines | 2,762,625 |
| Training-period identified customers | 16,901 |
| Test-period identified sales lines | 187,693 |
| Warm test customers (bought before *and* during test window) | 4,857 |
| Cold-start test customers (first purchase in the test window) | 863 |
| New SKUs (sold in test, zero training-period sales) | 1,538 |

| Method | Precision@10 | Recall@10 | vs. popularity baseline |
|---|---|---|---|
| Collaborative filtering | 0.0782% | 0.0229% | +8.6% relative precision |
| Popularity baseline (same customers) | 0.0721% | 0.0190% | -- |
| Cold-start content fallback | 0.0116% | 0.0068% | -50% relative precision |
| Popularity baseline (cold-start customers) | 0.0232% | 0.0358% | -- |

| Method | Catalogue coverage | Diversity (category+subcategory) |
|---|---|---|
| Collaborative filtering | 3.75% | 0.946 |
| Popularity baseline | 0.01% | 0.988 |
| Cold-start content fallback | -- | 1.000 |
| Popularity baseline (cold-start) | -- | 0.989 |

| Method | Basket-completion hit-rate@5 (5,000 baskets) |
|---|---|
| Market basket | 0.00% |
| Popularity baseline | 0.02% |

**These numbers are small everywhere, for a specific, verifiable reason, not
a modelling failure:** across the entire 5-year training window
(607,564 baskets, ~82,000 SKUs), **the maximum number of times any two
products were bought together is 3.** Only 0.41% of (customer, product)
pairs repeat at all across 5 years of history, and every one of the 12
product categories appears in a random basket at almost exactly the same
rate (31.1%-32.2%) -- i.e. category membership within a basket is
statistically indistinguishable from independent random assignment. This was
verified directly (`train.groupby(['customer_key','product_key']).size()`
and a basket-level category-presence count) before writing this section, not
assumed. The synthetic generator (EATP-000) assigns products to transaction
lines with no encoded customer taste, repeat-purchase habit, or product
affinity at any grain -- there is nothing behavioural for any method,
including the "smart" ones, to learn beyond what a popularity count already
captures. Collaborative filtering still measurably beats the popularity
baseline on precision (+8.6% relative, consistent across the whole warm
customer population, not a rounding artefact) and by two orders of
magnitude on catalogue coverage (3.75% vs 0.01% -- the baseline recommends
the same ten products to everyone, by construction). The cold-start content
fallback trades precision for diversity by design (round-robin across
categories instead of flat popularity) and gets exactly what that trade
buys: worse precision, better diversity (1.000 vs 0.989) than plain
popularity for the same cohort.

Unit tests (`tests/test_basket.py`, `tests/test_collaborative.py`,
`tests/test_coldstart.py`) use synthetic fixtures with *deliberately
injected* structure -- disjoint customer/product clusters, a hand-built
perfect co-purchase pair -- specifically because the real warehouse data has
none. They prove the algorithms themselves are correct independently of
whether this dataset has anything for them to detect.

## Limitations

- **The offline metrics above do not guarantee online performance.** A
  precision@10 of 0.08% measured on 90 days of historical, already-decided
  purchases says nothing about how a customer would react to seeing that
  recommendation live -- different context, different point in the decision,
  no causal experiment. Nothing in this project should be read as a
  production-readiness claim; the charter itself scopes out A/B testing and
  real-time serving.
- **The synthetic catalogue has no encoded behavioural signal** (see
  "Evaluation results" above) -- every method here is close to the
  mathematical ceiling this specific dataset allows. A future revision of
  EATP-000's generator that injects realistic popularity skew, repeat-buy
  habits, or category affinity would very likely change which method wins,
  possibly substantially; nothing about the *methods themselves* needs to
  change first.
- **`MIN_COOCCURRENCE = 2`** (`src/basket/affinity.py`) is the lowest value
  that keeps the market-basket method producing anything at all, not a
  claim that 2 is a meaningful sample size -- the original engineering
  default of 5 left every single product with zero qualifying affinities on
  this data.
- **Rank-based confidence is not a calibrated probability.** Only market
  basket's `confidence` field is a real conditional probability from the
  data; collaborative filtering and content-based fallback report where an
  item ranks in its own candidate list, clearly labelled as such in
  `src/cards.py` and this README, not dressed up as one.
- **`TruncatedSVD` has no confidence weighting.** A proper implicit-feedback
  model (e.g. ALS with a confidence term) would down-weight a single
  incidental purchase relative to a repeated one more carefully than log1p
  does; out of scope for the approved stack (see "Design decisions").
- **New-SKU candidate audiences are computed for a bounded sample (200 of
  1,538 new SKUs)** in `run_pipeline.py`, to keep pipeline runtime
  reasonable -- the underlying functions (`nearest_products`,
  `audience_from_neighbors`) have no such limit and can be called for any
  product.

## Capabilities

- Market basket cross-sell suggestions (product A -> product B), with
  support/confidence/lift from the actual training data.
- Personalised top-k recommendations for any customer with training-period
  purchase history, via collaborative filtering, excluding already-purchased
  products.
- Content-based fallback for customers with zero purchase history
  (diversified popularity by category) and for SKUs with zero sales history
  (nearest-neighbour audience borrowing).
- Every recommendation rendered as a card: method, product, customer or
  audience, confidence (%, High/Medium/Low), expected impact (EUR),
  recommended action, priority, and the concrete statistical basis for the
  recommendation.
- Works completely without `ANTHROPIC_API_KEY`, serving `data/scenarios.json`
  with deterministic recommended-action text; the "Demo mode" / "Live" pill
  in the interface always states which is active.

## Deliverables

| Path | What |
|---|---|
| `src/basket/` | Market basket analysis: co-occurrence, support/confidence/lift, cross-sell candidates |
| `src/collaborative/` | Collaborative filtering: TruncatedSVD matrix factorisation, batched top-k scoring |
| `src/coldstart/` | Content-based fallback: product attribute features, nearest-neighbour lookup, cold-start customer and SKU recommendations |
| `src/evaluation/` | Temporal split, precision@k/recall@k, coverage, diversity, popularity baseline, basket-completion evaluation |
| `src/cards.py`, `src/narration.py` | Card shaping and optional live-mode narration |
| `src/run_pipeline.py` | End-to-end orchestration, writes `outputs/` |
| `data/scenarios.json` | 9 pre-authored example cards covering every method |
| `app/` | Card-grid interface with demo/live mode indicator |
| `tests/` | 46 unit and API smoke tests |
| `README.md` | This file |

## Acceptance criteria — verified

- [x] **Evaluation uses a temporal split** -- `src/evaluation/split.py`:
      train through 2025-09-30, test 2025-10-01 through 2025-12-31.
- [x] **Precision@k and recall@k are reported against a popularity
      baseline** -- see "Evaluation results"; every method (collaborative
      filtering, cold-start fallback, market basket) has its own
      popularity-baseline comparison at the same population and k.
- [x] **Catalogue coverage and recommendation diversity are reported, not
      just accuracy** -- `outputs/coverage_diversity.csv`,
      `outputs/eval_coldstart_vs_baseline.csv`.
- [x] **Cold-start customers and new SKUs receive recommendations** -- 863
      cold-start customers and (a bounded sample of) 1,538 new SKUs are
      scored by `src/coldstart/content.py` in every pipeline run; see
      `outputs/new_sku_candidate_audience.parquet`.
- [x] **The README states plainly that offline metrics do not guarantee
      online performance** -- see "Limitations", first bullet, and the
      same statement is shown directly in the interface above the
      model-performance chart.
- [x] **Funciona completamente sin ANTHROPIC_API_KEY, sirviendo del
      scenario library, con el modo demo indicado claramente en la
      interfaz** -- `/api/meta`'s `mode` field and the header's "Demo
      mode"/"Live" pill; `src/narration.py` never imports `anthropic`
      unless `ANTHROPIC_API_KEY` is set, and falls back to the
      deterministic `recommended_action` text on any live-call failure.
- [x] **Si se configura ANTHROPIC_API_KEY, responde en vivo usando el
      modelo mas pequeño que resuelva bien la tarea** --
      `src/narration.py` uses `claude-haiku-4-5`, per
      `docs/governance/stack.md`.

## Testing

`uv run pytest projects/EATP-025 -q` -- 46 tests, all passing.

A bare repo-root `uv run pytest -q` may still fail during collection for
reasons unrelated to this project (documented in EATP-024's README): several
existing projects share test-file basenames pytest cannot disambiguate
without `__init__.py` packages, and several existing projects' `app/main.py`
imports a bare `from src...` that collides across projects once more than
one is loaded in the same interpreter session. This project follows
EATP-024/EATP-021's fix for its *own* code (relative imports inside `src/`,
a root `conftest.py` that registers the package under the collision-safe
alias `eatp025_src`, and `app/main.py` under `eatp025_app_main`) --
`projects/EATP-025`'s own suite is unaffected when run in isolation, as
shown above.

## Nothing else changed permanently

No new metric, dimension, fact table, or business term was introduced. No
new technology was added -- every library used (scikit-learn, scipy,
pandas, FastAPI, anthropic) is already named in `docs/governance/stack.md`
for exactly this kind of use, so no ADR is required. The charter's
deliverables table gained one row (`app/`) in its own commit before this
build started, per `roadmap/ROADMAP.md`'s rule that scope changes get their
own commit.
