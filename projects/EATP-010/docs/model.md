# EATP-010 — Design notes

Full account of what this project found and built, referenced by the
project README rather than repeated there.

## Bugs found and fixed (shared platform files, not just this project)

Both bugs below predate EATP-010 (registered during EATP-002/003) and are
fixed at the source — the semantic registry and, for the second, the
warehouse fact itself — not worked around in this project's own code.

### 1. OTIF / On-Time Delivery % / Fill Rate % counted cancelled and still-open lines

`docs/domains/procurement.md`: "Cancelled lines are excluded from all
performance metrics but retained in the fact." The registered formulas for
`otif_pct`, `on_time_delivery_pct` and `fill_rate_pct`
(`bramvel_platform/semantic/registry/procurement.yaml`) did not filter
`status`, so `CANCELLED` lines (1.5% of all lines, `receipt_date_key` and
`received_quantity` both effectively empty) and `OPEN` lines (not yet
received as of the query's period — no delivery outcome exists yet to judge)
both counted as denominator failures.

Measured, full history (2021-01-01 to 2025-12-31):

| Scope | OTIF % | Distance from the 91.4% generator parameter |
|---|---|---|
| All statuses (pre-fix) | 89.25% | 2.15 points — fails the charter's ±0.5 point criterion |
| `status = 'RECEIVED'` only (fixed) | 91.07% | 0.33 points — passes |

Fix: `otif_pct`, `on_time_delivery_pct` and `fill_rate_pct` now scope both
numerator and denominator to `status = 'RECEIVED'`. Same scoping applied in
`procurement_supplier_scorecard`'s own `received_lines` CTE (it can't just
call the registry — it needs a per-supplier breakdown the resolver's
single-grouped-aggregate query can't produce for suppliers with zero
orders). `bramvel_platform/semantic/tests/test_available_metrics_resolve.py
::test_otif_pct_matches_hand_sql` was pinned to the old (buggy) formula —
updated to the corrected one, since a hand-SQL regression test that encodes
the bug it should be catching isn't testing anything.

### 2. Supplier Lead Time / Lead Time Variability used the wrong receipt date

`docs/domains/procurement.md` states two *different* rules for two
*different* metrics on the same fact line:

- OTIF: "A line receiving multiple partial deliveries is evaluated at final
  receipt, using the last receipt date."
- Lead time: "Lead time is measured from order date to first receipt date."

`fact_purchase_order_line` only ever had one receipt-date column
(`receipt_date_key`, `MAX(receipt_date)` from the goods receipts — correct
for OTIF), so `supplier_lead_time` and `lead_time_variability` were joined
to it too, silently conflating the two rules. For the ~8% of lines with a
partial delivery this overstated lead time (using the *last* shipment
instead of the *first*) by about half a day on average across the network
(9.74 vs. the correct 9.26 days full-history).

Fix: added `first_receipt_date_key` to `fact_purchase_order_line`
(`MIN(receipt_date)` from the same goods-receipt grouping that already
produced `MAX(...)` as `receipt_date_key` — a one-line addition next to the
existing one, purely additive, no other column changed). `supplier_lead_time`
/ `lead_time_variability`'s `requires_dims` now join on
`first_receipt_date_key`; `procurement_supplier_scorecard` and the lead-time
distribution query in `app/main.py` do the same. `receipt_date_key` (last
receipt) is untouched and still what OTIF uses — the two were always meant
to answer different questions ("did it finish complete and on time" vs. "how
fast did delivery start"), not share a column.

Verified against a sample (`PO00000003`, line 131): two goods receipts,
2021-01-25 (2.65 units) and 2021-01-30 (1.48 units, final).
`receipt_date_key` = 2021-01-30 (correct, last), `first_receipt_date_key` =
2021-01-25 (correct, first).

Both fixes required a full-refresh of `fact_purchase_order_line` (it's
`materialized='incremental'`; a plain incremental run won't retroactively
backfill a new column onto existing rows) — done once as part of this
project, not a recurring step.

## `mart_procurement` design

Two tables, not more — everything else the charter's report sections need
(OTIF, lead time, monthly trends, spend by category) already resolves
through the semantic layer directly from `app/main.py`, per
`docs/architecture/platform.md` ("Semantic owns metrics — a dashboard never
re-implements a formula"). A mart table exists only where the resolver's
single-grouped-aggregate query genuinely can't produce the result:

- **`procurement_supplier_scorecard`** — one row per current supplier
  (2,840, `dim_supplier.is_current`), including the 1,272 with zero purchase
  orders. The resolver only ever aggregates rows present in a fact, so it
  would silently omit suppliers with no orders; this table is built the
  other way around, `dim_supplier` LEFT JOINed to the fact, specifically so
  the charter's "ranks all 2,840 active suppliers" criterion holds for
  suppliers who never ordered too (`overall_score` NULL, tied last at
  `overall_rank` via `RANK() ... NULLS LAST`, never coerced to 0 — a
  supplier with no history isn't "the worst supplier").
- **`procurement_spend_by_supplier_category_warehouse`** — one row per
  supplier × category × warehouse, full history. Feeds the Sankey and the
  Spend Analysis tab's breakdowns. Could theoretically be three
  simultaneous `resolve()` dimensions instead, but pre-aggregating avoids
  re-scanning 1.2M `fact_purchase_order_line` rows on every page load, and
  the Sankey needs supplier→category and category→warehouse-type link
  values in the same shape regardless.

### Two metrics with no catalog formula — local design decisions

Neither exists in `docs/catalogs/kpi-catalog.md`, and no field in the
generated source data supports the ideal version of either. Documented here
rather than invented silently, the same treatment EATP-009 gave its ABC
classification convention:

- **`quality_proxy_pct`** = Fill Rate % (capped at 1.0). There is no defect
  or rejection field anywhere in the generator's WMS output — Fill Rate is
  the best available proxy for delivery quality (a chronic under- or
  over-shipper is a real quality signal even without a defect flag). Capped
  at 1.0 so over-delivery (a documented data-quality exception, up to 105%)
  never scores *better* than a perfect fill.
- **`price_index_pct`** — this supplier's `ordered_quantity`-weighted average
  unit cost, divided by what the *same product mix* would have cost at the
  network's `ordered_quantity`-weighted average price per product. 100 =
  priced exactly at the peer average for the products it supplies; under
  100 is cheaper, over 100 is pricier. Deliberately not a raw average unit
  cost (meaningless across suppliers carrying different products) and not
  the catalog's `purchase_price_variance` (`status: blocked` — needs a
  standard-cost baseline the warehouse doesn't have; `dim_product.
  base_price_eur` is a selling price, not a procurement standard cost).

`overall_score` combines the three (50% OTIF, 25% quality proxy, 25% price
index, price capped at a 1.5× peer-average improvement so one extremely
cheap supplier can't dominate the score) into a single 0–100 ranking figure.

## Sankey design decision

`docs/governance/visualization-guide.md` specifies "Supplier -> Category ->
Purchases -> Centers -> Cost" as the primary chart. Read as *stages*, not a
5-node chain: Supplier and Category are real node columns; "Purchases" and
"Cost" describe what the flow *represents* (a purchase spend value), which
in a Sankey is the link width, not a third node column; "Centers" is the
warehouse network. Implemented as Supplier → Category → Warehouse type,
with link width = purchase spend (EUR):

- **Supplier**: top 12 by full-history spend, individually named; every
  other supplier collapsed into one "Other suppliers" node (2,840 individual
  supplier nodes would be unreadable and mostly noise).
- **Warehouse type**: Distribution Centre / Regional Warehouse (2 nodes),
  not all 22 individual warehouses — same legibility reasoning.

## Chart library fix (shared, `platform/design/static/charts.js`)

`buildBubble`/`buildScatter`'s value axes always started at 0. Fine for a
metric spanning a wide range, but every bubble chart this project needed
(OTIF % vs. price index, lead time vs. variability) clusters tightly around
a narrow real range (e.g. price index 85–115) — forcing the axis to 0 made
every bubble collapse into the same corner, which is a materially misleading
chart, not just an aesthetic nit. Added an `axisScale` option (default
`false`, so every existing/future caller's behaviour is unchanged) that
turns on ECharts' native `scale: true` axis behaviour when explicitly
requested. No other project uses either function yet, so this carries zero
regression risk.

## Known data-quality nuance carried, not fixed

`docs/domains/procurement.md`: "Promised dates are renegotiated in about 6%
of orders without the original being retained, which flatters on-time
performance." This is an accepted, documented synthetic-data characteristic
(same category as EATP-009's inventory-grain note) — not something this
project's OTIF fix touches or could touch, since the renegotiated
`promised_date` is the only one the warehouse ever receives.
