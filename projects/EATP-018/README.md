# EATP-018 — Customer Segmentation

| | |
|---|---|
| Charter | `roadmap/charters/EATP-018.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-012 (`Done`) |

## Objective

Segment the customer base into stable, interpretable and commercially
actionable groups, and prove the segments are real rather than artefacts
of the clustering — at `dev` scale (docs/business/parameters.md).

Two segmentations are produced and reported side by side, per the
charter's scope:

- **RFM baseline** — the standard, interpretable Recency/Frequency/
  Monetary quintile heuristic.
- **Behavioural clustering** — KMeans on purchase patterns, category
  affinity and channel, the primary segmentation the acceptance criteria
  and the mart table are built against.

## How to run

```bash
cd ~/bramvel
uv sync

# Warehouse must already be built (EATP-001), at dev scale, with
# EATP-012's mart_customer.customer_rfm already built.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb

# 1. RFM baseline + KMeans clustering + stability testing + profiling.
#    Writes everything under outputs/ (~15-25s at dev scale: no
#    gradient-boosted model to fit, unlike EATP-016/017's forecasters).
uv run python projects/EATP-018/src/run_pipeline.py

# 2. Build the segment mart from that output.
uv run dbt build --project-dir bramvel_platform/transform --select marts.customer.customer_segment

# 3. Serve the dashboard.
uv run uvicorn app.main:app --app-dir projects/EATP-018 --port 8018
# -> http://localhost:8018
```

`uv run pytest projects/EATP-018 -q` runs this project's own tests. Tests
that need the built mart/pipeline outputs skip cleanly (not fail) if steps
1-2 haven't run yet.

## Method

### Feature panel (`src/clustering/features.py`)

One row per current, identified customer (`dim_customer.is_current`,
`customer_key > 0`), parametrized by an as-of date:

- **Recency** — days since the customer's *lifetime* last purchase (not
  window-limited).
- **Frequency / Monetary / Average order value** — trailing-12-month
  window ending at as-of.
- **Category affinity** — share of trailing-12-month spend per category
  (12 categories, `docs/business/parameters.md`'s `CATEGORIES`).
- **Channel** — share of trailing-12-month spend per channel, restricted
  to the 3 of 6 canonical channels (Store, Web, Click&Collect) that
  actually have transactional data at this generator scale
  (`dim_sales_channel.sql`'s own header comment) — the other 3 would be
  constant-zero, zero-variance columns.

Identity is resolved through `customer_id` across every `dim_customer`
Type-2 version before aggregating, then the current version's descriptive
attributes are attached — the same convention EATP-012's
`mart_customer.customer_rfm` uses, and this module's own regression test
(`tests/test_features.py`) checks its output matches that mart exactly at
`as_of = HISTORY_END`.

**A large, real population has no purchase history at all.** At `dev`
scale, 5,851 of 15,000 current customers (39%) have never purchased
anything — registered loyalty members who never activated
(`docs/domains/customer.md`'s identification-rate gap, seen from a
different angle). Their recency is undefined; this pipeline fills it with
a sentinel (days since history start, i.e. "longer than the entire
observable window") rather than dropping them — a "never activated"
population is a real, commercially relevant segment, not noise to
discard.

### Behavioural clustering (`src/clustering/model.py`)

StandardScaler + KMeans on 19 features (4 purchase-pattern measures,
log1p-transformed to tame the generator's Pareto skew, + 12 category
shares + 3 channel shares). **k is chosen by the highest silhouette score
across k = 2-10**, not picked by eye off an elbow curve:

| k | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|
| Silhouette | 0.628 | 0.629 | 0.571 | 0.608 | 0.605 | 0.612 | 0.616 | 0.621 | **0.630** |

**k = 10** wins, but scores are close across every candidate (0.57-0.63)
— the dominant, easy-to-separate signal is active vs. dormant, and
additional clusters mostly refine the active population. Checked directly
(`outputs/cluster_profile.csv`): with k = 10, 7 of the 10 clusters are
genuine **category specialists** (≥30% of the cluster's own spend
concentrated in one category — Frozen, Health & Beauty, Baby, Home &
Living, General Merchandise, Beverages, Bakery), which is exactly the
behavioural structure the charter's scope asks the clustering to find, not
an artefact of a near-tied silhouette score.

### Stability testing (`src/clustering/stability.py`)

The final model (fit once, at `as_of = HISTORY_END`) is never re-fit. Each
of 20 quarter-ends across the full history gets its own feature panel,
scored against the *existing* centroids via `KMeans.predict()` (nearest-
centroid reassignment) — re-clustering independently every quarter would
create a label-matching problem (cluster 2 in Q1 isn't necessarily cluster
2 in Q2) and would test a different question (does the method converge to
similar groups) than the one that matters (does an individual customer's
assigned segment hold still).

### Segment profiling (`src/clustering/profiling.py`)

Naming is data-driven, not a hardcoded index → name table (KMeans cluster
indices are arbitrary and reorder between runs): a cluster with ~zero
trailing-12-month spend is named "Dormant / Never Active"; a cluster where
one category holds ≥30% of its own spend is named "Category Specialists
— `<category>`"; everything else is ranked by average monetary value and
named from a small bank ("Loyal Customers", "Core Regulars", ...). Each
name maps to a templated commercial recommendation that references the
cluster's own top category/channel.

## Results

**RFM baseline** (`outputs/rfm_segment_summary.csv`) — 9 segments,
including an explicit "Never Purchased" bucket (see the feature-panel note
above: folding that 39%-of-the-base tied population into the same
percentile ranking as genuine purchasers was tried first and rejected —
it compressed every real purchaser's score into the top 3 quintiles
regardless of actual recency/frequency, an artefact `src/rfm/segment.py`'s
own docstring documents):

| RFM Segment | Customers | % Base | % Revenue |
|---|---|---|---|
| Champions | 2,775 | 18.5% | 73.8% |
| Loyal Customers | 872 | 5.8% | 14.4% |
| Needs Attention | 1,361 | 9.1% | 7.8% |
| At Risk | 330 | 2.2% | 1.8% |
| About To Sleep | 1,309 | 8.7% | 1.0% |
| Promising | 421 | 2.8% | 0.7% |
| New Customers | 251 | 1.7% | 0.5% |
| Lost | 1,830 | 12.2% | 0.0% |
| Never Purchased | 5,851 | 39.0% | 0.0% |

**Behavioural clusters** (`outputs/cluster_profile.csv`, k = 10, silhouette
0.630) — sorted by revenue contribution:

| Segment | Customers | % Base | % Revenue | Top category | Recommendation |
|---|---|---|---|---|---|
| Loyal Customers | 4,307 | 28.7% | 85.2% | — (broad basket) | Loyalty-tier perks, early access, referral incentives |
| Core Regulars | 316 | 2.1% | 3.5% | — (broad basket) | Cross-category bundles, frequency-building offers |
| Category Specialists — Home & Living | 324 | 2.2% | 2.0% | Home & Living (36%) | Lead creative with Home & Living, cross-sell adjacent |
| Category Specialists — Health & Beauty | 315 | 2.1% | 1.8% | Health & Beauty (35%) | Lead creative with Health & Beauty, cross-sell adjacent |
| Category Specialists — Baby | 319 | 2.1% | 1.8% | Baby (37%) | Lead creative with Baby, cross-sell adjacent |
| Category Specialists — General Merchandise | 284 | 1.9% | 1.7% | General Merchandise (40%) | Lead creative with General Merchandise, cross-sell adjacent |
| Category Specialists — Beverages | 319 | 2.1% | 1.5% | Beverages (33%) | Lead creative with Beverages, cross-sell adjacent |
| Category Specialists — Frozen | 251 | 1.7% | 1.3% | Frozen (36%) | Lead creative with Frozen, cross-sell adjacent |
| Category Specialists — Bakery | 276 | 1.8% | 1.2% | Bakery (37%) | Lead creative with Bakery, cross-sell adjacent |
| Dormant / Never Active | 8,289 | 55.3% | 0.0% | — | Low-cost reactivation only; exclude from paid spend |

**Stability** (`outputs/stability_report.csv`) — average **89.7%** of
customers keep the same cluster between consecutive quarters across all 19
quarter pairs in the history; the *worst* individual pair is **85.7%**
(2025 Q3 → Q4). Both clear the charter's 80% bar.

**Pareto check** — the charter's acceptance criterion is checked on two
bases, since they answer different questions:

- Apples-to-apples against the documented pattern (top 20% of customers =
  58% of identified revenue, `docs/engineering/synthetic-data.md`):
  lifetime net sales, restricted to the 9,149 customers who have ever
  purchased anything → top 20% hold **61.4%** of revenue. Close to the
  documented figure.
- Within the exact population and window the segments themselves are
  built on (all 15,000 current customers, trailing 12 months, including
  the 39% who never purchased) → top 20% hold **82.5%**. Reads more
  concentrated than the documented figure by construction — it is
  measuring the same Pareto pattern layered on top of the dormant
  population's zero contribution.

**2D visualization** — the dashboard's scatter plot projects the same 19
scaled clustering features to 2 dimensions via PCA (explains 52.8% of
feature variance: PC1 47.7%, PC2 5.0%). A 2D view necessarily loses detail
a 19-dimensional clustering used — most visibly, the 7 category-specialist
clusters overlap substantially in this projection despite being genuinely
distinct in the full feature space (each concentrated in a different
category), because "distinct in one category dimension out of 12" doesn't
have to translate into "far apart in the 2 directions of greatest overall
variance." The segment table below the scatter is the reliable source for
what actually distinguishes each segment.

## Acceptance criteria — verified

- [x] **Cluster count is justified by a stated method, not chosen
      arbitrarily** — silhouette score across k = 2-10, highest wins
      (k = 10). Full score table in Method above and `outputs/
      silhouette_scores.csv`.
- [x] **Segments are stable — over 80% of customers keep their segment
      across consecutive quarters** — 89.7% average, 85.7% minimum, all
      19 quarter pairs clear 80%. `outputs/stability_report.csv`.
- [x] **Every segment has a name, a profile and a commercial
      recommendation** — `outputs/cluster_profile.csv`, all 10 rows;
      dashboard's Segments tab.
- [x] **Segment revenue distribution reflects the generator's Pareto
      pattern** — 61.4% (lifetime, ever-purchased basis) vs. the
      documented 58%. See Results above for why two bases are reported.
- [x] **RFM baseline is reported alongside the clustering result** —
      `outputs/rfm_segment_summary.csv`; dashboard's RFM Baseline tab.

## Design decisions

- **Reused `mart_customer.customer_rfm` (EATP-012) for the RFM baseline**
  rather than recomputing recency/frequency/monetary — it is already the
  canonical per-customer snapshot as of `docs/business/parameters.md`'s
  "current date for analysis". `docs/architecture/platform.md`: "Warehouse
  owns grain."
- **Never-purchased customers scored separately from the RFM quintile
  ranking** (`src/rfm/segment.py`) — a large tied block at one sentinel
  value breaks percentile-rank quintiles; see that module's docstring for
  the mechanism and the regression test (`tests/test_rfm.py`) that pins
  it.
- **k selected by silhouette, not elbow-on-inertia** — a single reportable
  number per candidate k, directly satisfying the "stated method" wording
  of the acceptance criterion, rather than a subjective knee in a curve.
- **Stability via nearest-centroid reassignment to one fixed model**, not
  independent re-clustering per quarter — avoids the cross-run
  label-matching problem and tests the question that matters (does a
  customer's own segment hold still).
- **`app/` added to the charter's deliverables** during this project's
  Phase 2 (not originally listed) — the charter already loaded
  `design-system.md`/`visualization-guide.md`/`charts.js`, and
  `visualization-guide.md` explicitly assigns EATP-018 a scatter plot of
  ML-generated clusters, the same pattern EATP-016/017 (its immediate
  Advanced Analytics siblings) already follow. Flagged to Kevin and
  approved before building.

## Limitations

- **2D scatter is a lossy view of a 19-dimensional clustering** (52.8%
  variance explained) — see Results above. Read the segment table, not
  cluster proximity in the scatter, for what actually distinguishes two
  segments.
- **`avg_order_value_eur` and the four log1p-transformed features are the
  only continuous purchase-pattern signals** — no basket-size or
  return-rate feature is included (out of the charter's stated scope:
  "purchase patterns, category affinity and channel").
- **Category-specialist clusters are structurally similar to each other**
  (same shape: one dominant category, moderate value, ~300 customers
  each) — genuinely distinct in which category they specialize in, but a
  campaign team may reasonably choose to treat them as one "specialists"
  family with per-category creative rather than 7 fully separate
  segments.
- **Channel features cover only 3 of 6 canonical channels** (Store, Web,
  Click&Collect) — App, Marketplace and Telesales have no transactional
  data at this generator scale (`dim_sales_channel.sql`), so they carry no
  signal to cluster on.
- Same scope note as every EATP-012-derived table: identification rate is
  62% of transactions overall and varies 41%-78% by store format
  (`docs/domains/customer.md`), so this segmentation is biased toward
  identified, large-format shoppers.

## Permanent knowledge (Phase 5)

- **New mart table**: `bramvel_platform/transform/models/marts/customer/
  customer_segment.sql`, documented in `_customer__schema.yml`. No new
  conformed dimension or fact — `customer_segment` follows the existing
  ML-output-mart pattern (EATP-016/017), not a new architectural shape.
- **No new metric, business term or technology** — RFM and clustering are
  this project's own method, not a `kpi-catalog.md` metric; `scikit-learn`
  is already an approved technology (`docs/governance/stack.md`).
- **Charter scope change**: `roadmap/charters/EATP-018.md`'s Deliverables
  table updated to add `app/` and `app/static/` (see Design decisions
  above), in its own commit before the rest of this project's work.
