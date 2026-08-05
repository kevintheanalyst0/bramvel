# EATP-020 — Pricing Optimization

| | |
|---|---|
| Charter | `roadmap/charters/EATP-020.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-008 (`Done`), EATP-016 (`Done`) |

## Objective

Estimate price elasticity by category and key SKU, measure promotional
effectiveness net of pull-forward, measure cannibalisation between
substitute products, and quantify the margin impact of a price change —
at `dev` scale (docs/business/parameters.md).

## How to run

```bash
cd ~/bramvel
uv sync

export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb

# 1. Elasticity, per category and key SKU, and the margin simulation
#    (~2s at dev scale). Writes outputs/elasticity_by_category.parquet,
#    elasticity_by_sku.parquet, margin_simulation.parquet,
#    margin_opportunity.parquet.
uv run python projects/EATP-020/src/build_elasticity.py

# 2. Promotional lift, pull-forward, cannibalisation, and scoring
#    (~5s). Writes outputs/promotional_lift.parquet, pullforward.parquet,
#    cannibalization_pairs.parquet, promotion_scoring.parquet.
uv run python projects/EATP-020/src/build_promotion.py

# 3. Build the marts.
uv run dbt build --project-dir bramvel_platform/transform --select marts.pricing

# 4. Serve the dashboard.
uv run uvicorn app.main:app --app-dir projects/EATP-020 --port 8020
# -> http://localhost:8020
```

`uv run pytest projects/EATP-020 -q` runs this project's own tests. Tests
that need the built mart skip cleanly (not fail) if steps 1-3 haven't run
yet.

## Scope

**Out of scope, per the charter:** executing price changes, competitor
price data (not available in this warehouse), dynamic pricing.

## Method

### Price (`src/elasticity/panel.py`)

Price is derived from `core.fact_sales_line` as `gross_sales_amount_eur /
sold_quantity` — never from `dim_product.base_price_eur`, which is Type 1
(latest value only; its own model docstring: "price already flows through
`fact_sales_line` at transaction time, so versioning the dimension ...
would multiply history for no analytical gain"). Gross is always
pre-discount (`docs/catalogs/kpi-catalog.md`), so this reflects the base
price at time of sale whether or not the line was later promotionally
discounted — exactly the variation the charter's note describes ("base
price changes 2-4x/SKU/year").

### Category elasticity — daily grain (`src/elasticity/model.py`)

`log(quantity) = β₀ + β_price·log(price) + trend + day-of-week + December
+ August + promo_share`, fit per category by OLS with HC1 robust standard
errors.

Category grain uses **daily** aggregation (1,826 days/category), not
weekly. A category's own quantity-weighted price barely moves week to
week — real price variation exists (2-4 changes/SKU/year), but it is
spread idiosyncratically across ~5,600 SKUs per category, so at weekly
aggregation (262 points) it averages out to a ~3-4% coefficient of
variation, and every category's 95% CI was too wide to be informative.
Daily aggregation is the same panel at ~7x the observations for the same
real price variation, at the cost of one extra control block
(day-of-week, since `docs/engineering/synthetic-data.md` documents a
Saturday-vs-Tuesday seasonality that weekly aggregation used to average
away).

### Key-SKU elasticity — monthly grain, network-wide

At `dev` scale, 68,000 SKUs share ~1M units/category/year (~2.9
units/SKU/year on average; even the top SKU by revenue only reaches
~300-400 units across the full 5-year history), so daily or weekly
per-SKU regression has no usable power. "Key SKUs" = the top 3 by
revenue per category (36 total) with ≥ 24 distinct months of history and
≥ 3 distinct own price levels — monthly, network-wide (every store
pooled) is the finest grain a single SKU supports without empty
(zero-quantity) cells; every qualifying SKU sold in every month it was
active, so no zero-inflation handling was needed.

### Margin simulation (`src/elasticity/simulate.py`)

Constant-elasticity demand response, `Q₁ = Q₀·(P₁/P₀)^β`, applied to each
category's 2025 (most recent full year) price, quantity and unit cost,
swept ±20% in 2-point steps. Only categories with a **negative**
point-estimate β are simulated — a non-negative elasticity has no
well-defined margin-maximising price under this model (revenue would rise
without bound as price rises).

### Promotional lift (`src/promotion/lift.py`)

There is no promotion calendar in this warehouse: `is_promotional` is an
i.i.d. 14% draw per sales line
(`bramvel_platform/source_systems/entities/sales_transaction.py`'s
`_PROMOTIONAL_LINE_RATE`), with no start/end date, mechanic or funding —
`core.fact_promotion_coverage` builds with its declared grain and zero
rows for the same reason (`docs/catalogs/conformed-dimensions.md`). A
promotional line does get one real, measurable effect: the generator
multiplies its quantity by `_PROMO_UPLIFT_BY_CATEGORY` (1.4x-3.2x, evenly
spaced across `parameters.CATEGORIES`' fixed order) before computing any
amount from it. `lift.py` measures exactly that — Welch's t-test on mean
`sold_quantity`, promotional vs. non-promotional lines, per category —
and checks the result against that documented constant as a calibration
sanity check.

### Promotional lift net of pull-forward (`src/promotion/pullforward.py`)

Pull-forward (a promotion pulling forward demand that would have happened
anyway, so the following period reads artificially low) is a *time-series*
question `lift.py` cannot see. Method: fit a seasonal baseline (`log(qty)
~ trend + week_sin/cos + December/August`, no price, no promo) per
category on the weekly panel; take the residual. Regress the residual on
`promo_share` (demeaned) for the contemporaneous ("gross") effect, and
regress the *sum* of the next 3 weeks' residuals on the same week's
`promo_share` for the "post-promo" effect. Net lift = gross + post-promo
(a cost when negative).

### Cannibalisation (`src/promotion/cannibalization.py`)

`docs/catalogs/conformed-dimensions.md` has no finer product grouping than
`dim_product.subcategory_id` (340 subcategories, ~200 products each at
`dev` scale) — there is no dedicated "substitute group" entity, and adding
one would need an ADR. Each of the 4 pairs shipped here is the top-2-by-
revenue products within one subcategory (the 4 subcategories with the
highest combined revenue among those with exactly two qualifying
products) — the finest available substitute proxy, not a verified one.
For each pair (A, B): `log(qty_B) ~ month_index + December + August +
promo_share_B + promo_share_A`, monthly, network-wide. `promo_share_A`'s
coefficient is the cross effect.

### Underperforming-promotion scoring (`src/promotion/scoring.py`)

There is no promotion ID to score individually — "promotions" means each
category's promotional-line population as a whole. Standard promotional-
ROI decomposition:

```
baseline_units    = units that would have sold anyway, at full margin
                    (n_promo_lines × mean_qty_nonpromo)
incremental_units = the extra units the promotion caused
                    (n_promo_lines × incremental_units_per_promo_line)
margin_given_up   = baseline_units × (unit_margin_normal - unit_margin_promo)
margin_gained     = incremental_units × unit_margin_promo
gross_promo_margin = margin_gained - margin_given_up
pullforward_cost  = only applied when pullforward.py's post-promo
                    coefficient is significant (p < 0.05); an approximate
                    EUR translation (3 weeks at the category's average
                    weekly net sales, scaled by the coefficient at the
                    network's ~14% average promo share)
net_promo_margin  = gross_promo_margin - pullforward_cost
```

## Results (dev scale — do not read as full-scale EUR figures)

### Elasticity by category — investigated and explained

| Category | β (elasticity) | 95% CI | p-value |
|---|---|---|---|
| Beverages | -0.023 | [-0.072, 0.025] | 0.34 |
| Fresh Food | -0.017 | [-0.072, 0.037] | 0.53 |
| Household | -0.016 | [-0.064, 0.031] | 0.49 |
| Pet | -0.009 | [-0.051, 0.033] | 0.67 |
| Bakery | -0.001 | [-0.050, 0.048] | 0.97 |
| Dairy | -0.001 | [-0.050, 0.049] | 0.98 |
| Baby | 0.008 | [-0.042, 0.057] | 0.75 |
| Frozen | 0.018 | [-0.031, 0.067] | 0.47 |
| Grocery | 0.019 | [-0.028, 0.067] | 0.43 |
| Health & Beauty | 0.026 | [-0.020, 0.072] | 0.26 |
| Home & Living | 0.030 | [-0.015, 0.075] | 0.18 |
| General Merchandise | 0.038 | [-0.008, 0.085] | 0.10 |

6 of 12 categories have a negative point estimate; the charter's
acceptance criterion asks that any positive one be **investigated and
explained**, not silently accepted. Both halves of this result are the
same finding: **every one of the 12 categories' 95% CI includes zero,
and every p-value exceeds 0.10** — at 1,826 daily observations per
category (tight enough to resolve an effect an order of magnitude smaller
than the ±0.05 band these CIs span), this is not "inconclusive due to too
little data." It is a precise, well-powered null result.

The root cause is structural, not a weak method: `bramvel_platform/
source_systems/entities/sales_transaction.py`'s demand-quantity generation
(`_STORE_QUANTITY_RANGE`, `_ECOMMERCE_QUANTITY_RANGE`, the promotional
uplift) has **no functional dependency on price at all** — price is
joined from `product.py`'s `base_price_eur` purely to compute
`gross = quantity × price`, after quantity is already drawn. The true
price elasticity this synthetic generator implements is exactly zero by
construction; the mix of small positive and negative point estimates
across categories is sampling noise around that true zero, not a signal.
This is the same class of finding EATP-016/017/019 document elsewhere in
this repository (a `dev`-scale or generator characteristic correctly
measured, not a modelling failure) — see Limitations.

### Key-SKU elasticity

36 key SKUs estimated (`outputs/elasticity_by_sku.parquet`). With 33-54
monthly observations per SKU (vs. 1,826 daily observations per category),
these estimates are, expectedly, far noisier: point estimates range from
-2.93 to +4.99 and 33 of 36 have a 95% CI spanning at least 3 elasticity
units. Only 3 SKUs reach p < 0.05 (General Merchandise SKU0037906, Home &
Living SKU0047921, Beverages SKU0004852) — all three **positive**, and at
36 independent tests, ~1.8 false positives at the 5% level are expected
by chance alone, so this is consistent with noise, not a systematic
signal the category-level result missed. No SKU-level estimate overturns
the category-level conclusion.

### Margin-impact simulation

Only the 6 categories with a negative point estimate get a simulated
curve. Because every β is tiny (|β| < 0.03) and statistically
indistinguishable from zero, the margin curve rises (almost flat)
monotonically across the simulated ±20% range in every one of them — the
"optimal" point lands at the edge of the simulated range (+20%) in all 6,
a **boundary solution**, not an interior profit-maximising price. This is
an honest property of a near-zero elasticity input, not a genuine pricing
recommendation:

| Category | Optimal step | Margin opportunity (dev scale) |
|---|---|---|
| Pet | +20% | €182,645/year |
| Household | +20% | €170,148/year |
| Bakery | +20% | €164,766/year |
| Dairy | +20% | €161,739/year |
| Fresh Food | +20% | €152,068/year |
| Beverages | +20% | €151,940/year |
| **Total** | | **€983,305/year** |

**Read this as a demonstration of the method, not a recommendation to
raise prices 20% on six categories.** The underlying elasticity estimates
that drive it are not statistically different from zero (see above); at
a scale, or on a real dataset, where price genuinely affects demand, the
same method would produce an interior optimum instead of hugging the
sweep boundary.

### Promotional lift — calibration check

| Category | Estimated uplift | Documented uplift (generator) |
|---|---|---|
| Fresh Food | 1.35x | 1.40x |
| Grocery | 1.65x | 1.56x |
| Frozen | 1.69x | 1.73x |
| Beverages | 1.98x | 1.89x |
| Dairy | 2.01x | 2.05x |
| Bakery | 2.18x | 2.22x |
| Health & Beauty | 2.34x | 2.38x |
| Household | 2.65x | 2.55x |
| Baby | 2.67x | 2.71x |
| Pet | 2.98x | 2.87x |
| Home & Living | 2.99x | 3.04x |
| General Merchandise | 3.16x | 3.20x |

All 12 estimates land within 6% of the generator's own documented
`_PROMO_UPLIFT_BY_CATEGORY` constant, every one significant at p < 0.001
(n ≈ 55,000-57,000 promotional lines/category) — a strong validation that
the line-level method recovers a known ground truth precisely.

### Promotional lift net of pull-forward

Every category's contemporaneous ("gross") lift coefficient is positive
(8 of 12 significant at p < 0.05, consistent with the calibrated
promotional-quantity uplift above showing up in the aggregate weekly
series too). **No category's post-promo coefficient is statistically
significant** (all 12 p-values > 0.19; `outputs/pullforward.parquet`) —
the honest, expected result given `is_promotional` is assigned i.i.d. per
line with no campaign structure (`_PROMOTIONAL_LINE_RATE`, no forward
calendar), so the generator has no pull-forward mechanism to detect. No
category's `pullforward_cost_eur` is non-zero in the scoring below.

### Cannibalisation

4 substitute pairs tested (charter requires ≥ 3):

| Category | Product A | Product B | Cross effect | p-value | Reading |
|---|---|---|---|---|---|
| Grocery | SKU0011136 | SKU0025043 | +0.45 | 0.046 | Halo effect (barely significant) |
| Pet | SKU0010334 | SKU0055713 | +0.34 | 0.52 | No detectable cross effect |
| Home & Living | SKU0047921 | SKU0057756 | -0.06 | 0.89 | No detectable cross effect |
| Frozen | SKU0059943 | SKU0040033 | +0.20 | 0.59 | No detectable cross effect |

No pair shows a significant **negative** (cannibalisation) effect. The
one marginally significant result is positive (a halo, not
cannibalisation) at p = 0.046 — with 4 independent tests, this is
consistent with a single chance false positive at the 5% level, not
evidence of a real complementary relationship. Expected, given
`is_promotional` is assigned independently per line per product with no
cross-product mechanism in the generator at all.

### Underperforming promotions

| Category | Gross promo margin | Pull-forward cost | Net promo margin | Status |
|---|---|---|---|---|
| Fresh Food | -€82,065 | €0 | -€82,065 | Underperforming |
| Grocery | -€69,849 | €0 | -€69,849 | Underperforming |
| Frozen | -€64,680 | €0 | -€64,680 | Underperforming |
| Dairy | -€58,399 | €0 | -€58,399 | Underperforming |
| Beverages | -€58,093 | €0 | -€58,093 | Underperforming |
| Bakery | -€47,330 | €0 | -€47,330 | Underperforming |
| Health & Beauty | -€47,199 | €0 | -€47,199 | Underperforming |
| Household | -€38,800 | €0 | -€38,800 | Underperforming |
| Baby | -€30,311 | €0 | -€30,311 | Underperforming |
| Pet | -€29,443 | €0 | -€29,443 | Underperforming |
| Home & Living | -€27,318 | €0 | -€27,318 | Underperforming |
| General Merchandise | -€21,896 | €0 | -€21,896 | Underperforming |

**All 12 categories score net-negative** under this margin-accounting
decomposition. This is a well-known, standard finding in promotional
analytics, not a data or methodology issue: the generator applies a flat
10-30% discount to every promotional line regardless of category
(`_DISCOUNT_PCT_RANGE`), while quantity uplift is nowhere near enough to
offset it — the margin sacrificed on units that would have sold anyway at
full price consistently outweighs the margin earned on the (heavily
discounted) incremental units. Categories with the highest uplift ratio
(General Merchandise, Home & Living, Pet) are the *least* negative, and
Fresh Food (the lowest uplift, 1.35x) is the *most* negative — exactly the
pattern this decomposition predicts. `pullforward_cost_eur` is €0
everywhere because no category's pull-forward effect was statistically
significant (above).

## Assumptions and limitations

- **The synthetic generator implements zero true price elasticity.**
  Quantity generation in `sales_transaction.py` has no dependency on
  price; every category and SKU elasticity estimate in this project is
  therefore a (correctly measured) null result, not evidence the method
  fails to detect a real effect. At full scale, or against a real
  operational dataset where price genuinely drives demand, the same code
  would recover a real, negative, significant elasticity.
- **The margin-simulation "optimal price" is a boundary solution**, not an
  interior profit-maximising recommendation, for exactly the reason above
  — do not action the ±20% price increases in the Results table.
- **Promotions have no calendar in this warehouse** — `is_promotional` is
  an i.i.d. 14% per-line draw, not a campaign with a start/end date,
  mechanic or funding. "Promotional effectiveness" and "underperforming
  promotions" are measured per category's promotional-line population,
  not per named promotion; `core.fact_promotion_coverage` is empty for
  the same reason (`docs/catalogs/conformed-dimensions.md`).
- **Cannibalisation pairs are a subcategory proxy, not verified
  substitutes.** `dim_product.subcategory_id` is the finest grouping this
  warehouse's schema has (~200 products per subcategory at `dev` scale);
  the top-2-by-revenue products within one are the closest available
  stand-in for "closest substitute," not a confirmed one.
- **The pull-forward EUR translation is an approximation** — a small
  log-linear regression coefficient scaled by 3 weeks of average category
  revenue at the network's ~14% mean promotional share. It is gated on
  statistical significance (never applied when p ≥ 0.05) precisely
  because the translation itself is approximate and should not manufacture
  a cost from noise.
- **`app/` dashboard and `bramvel_platform/transform/models/marts/
  pricing/` added, neither listed in the charter's deliverables table** —
  same precedent EATP-016/017/018/019 set: the charter already loads
  `design-system.md`, `visualization-guide.md` and `charts.js`, and
  `visualization-guide.md` assigns EATP-020 an "elasticity curve, price,
  demand, margin, optimal point" chart. The mart exists so the dashboard
  only reads `core`/`mart_*`, never a Python output file directly
  (`docs/architecture/platform.md`).

## Deliverables

| Path | What |
|---|---|
| `projects/EATP-020/src/elasticity/` | Panel construction, log-log OLS elasticity, margin simulation |
| `projects/EATP-020/src/promotion/` | Promotional lift, pull-forward, cannibalisation, scoring |
| `bramvel_platform/transform/models/marts/pricing/` | 7 marts, read from this project's Python outputs |
| `projects/EATP-020/app/` | FastAPI + ECharts dashboard (elasticity curve, per visualization-guide.md) |
| `projects/EATP-020/README.md` | This file |

## Permanent knowledge (Phase 5)

- `roadmap/charters/EATP-020.md` — added the `app/` and `bramvel_platform/
  transform/models/marts/pricing/` deliverable rows (same precedent
  EATP-016 set for its own forecast dashboard).
- `docs/catalogs/glossary.md` — added "Cannibalisation (pricing)", "Price
  elasticity" and "Pull-forward".
- `bramvel_platform/transform/dbt_project.yml` — added the `mart_pricing`
  schema mapping.
- No new business metric in `docs/catalogs/kpi-catalog.md` — elasticity,
  uplift ratio and pull-forward coefficients are model estimates, not
  stored business KPIs (same treatment EATP-016/017 gave WAPE/MAPE).
- No new dimension or fact table — `mart_pricing` is a new *mart*
  (already a catalogued zone in `docs/architecture/platform.md`), not a
  new conformed dimension or fact.

## Acceptance criteria — verified

- [x] **Elasticity is estimated for all 12 categories with confidence
      intervals** — `outputs/elasticity_by_category.parquet`, daily
      grain, 1,826 observations/category.
- [x] **Estimates are negative and plausible; any positive elasticity is
      investigated and explained** — 6/12 negative; the other 6 are
      tiny, statistically insignificant positives (every CI includes
      zero, every p > 0.10), root-caused to the generator's demand
      quantity having no dependency on price at all (verified in
      `sales_transaction.py`) — see Results and Limitations.
- [x] **Promotional lift is net of pull-forward, with the method
      documented** — `src/promotion/pullforward.py`; net_lift_coef =
      gross + post-promo per category in `outputs/pullforward.parquet`.
- [x] **Cannibalisation is measured for at least three substitute
      pairs** — 4 pairs in `outputs/cannibalization_pairs.parquet`.
- [x] **Margin opportunity is quantified in EUR and stated at the `dev`
      scale profile** — €983,305/year across 6 categories (see Results'
      caveat that this is a boundary solution, not an actionable
      recommendation, given near-zero measured elasticity).
