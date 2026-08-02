# EATP-015 — Design notes

Full account of what this project found and built, referenced by the
project README rather than repeated there.

## Bug found and fixed (shared platform file, not just this project)

### `fact_shipment` silently dropped `promised_delivery_date`

`stg_tms__shipment` has always carried `promised_delivery_date` (the source
generator, `shipment.py`, has always produced it), but
`core/facts/fact_shipment.sql` never selected it into the built table — only
`dispatch_date_key` and `delivery_date_key` made it through. That single
missing column left `on_time_delivery_pct_logistics` and
`perfect_order_rate_pct` marked `status: blocked` in
`bramvel_platform/semantic/registry/logistics.yaml` since EATP-002/003, for
no real reason: the data needed was already there, one join away.

Fix: added `promised_delivery_date_key` to `fact_shipment.sql` (same
`strftime(..., '%Y%m%d')` pattern as the other two date keys), added it to
`_facts_finance_logistics__schema.yml` with a `dim_date` relationship test,
and unblocked both metrics in `logistics.yaml`. No data was invented — this
is a bug fix, not a new synthetic field, unlike the second change below.

## Data genuinely missing, added as a synthetic field (not a bug fix)

Perfect Order Rate % (`docs/catalogs/kpi-catalog.md`: "Orders on time AND
complete AND undamaged / total orders") needs completeness and damage
signals that no source system has ever produced — `shipment.py` had no field
for either, and nothing in `docs/business/parameters.md` gives a rate to
calibrate one against. `docs/domains/logistics.md`'s own Delivery process
step ("arrival is confirmed, discrepancies and damage recorded") implies the
data should exist; it simply was never built.

Added `is_complete` / `is_undamaged` to `shipment.py`, generated the same
way as the existing `_ON_TIME_RATE` (0.90) and `_FAILURE_RATE` (0.03)
constants already in that file: undocumented implementation-choice rates,
not invented business figures — `_COMPLETE_RATE = 0.97`,
`_UNDAMAGED_RATE = 0.98`. A `FAILED` leg gets both `false` by construction
(there was no delivery to inspect), not a random draw. Propagated through
`stg_tms__shipment` and `fact_shipment` as two new boolean columns.
Regenerating the raw shipment data was required (`CHANGELOG.md` entry
2026-08-02) — a plain `dbt build` alone would not add columns to already
generated Parquet.

## Grain decision: perfect order rate is scoped to receiver-facing legs

`docs/domains/logistics.md`: "A shipment is one leg" and "on time is
measured against the promised delivery date communicated to the receiver,
not the internal plan." `fact_shipment` also carries a `leg_number = 1`
convention used by the existing `shipments` metric to collapse a multi-leg
journey into one count — but that convention is wrong for on-time/perfect-
order, not just a different choice: for a two-leg e-commerce order,
`leg_number = 1` is the internal DC-to-RW hop, which the generator always
marks `DELIVERED` with `promised_delivery_date` set equal to
`actual_delivery_date` (it is definitionally always "on time"). Using
`leg_number = 1` for on-time/perfect-order would silently inflate both
metrics for every e-commerce order by scoring the wrong leg.

Both `on_time_delivery_pct_logistics` and `perfect_order_rate_pct` are
instead scoped to `destination_type <> 'warehouse'` — every receiver-facing
leg (`store` for click-and-collect, `customer` for e-commerce last-mile),
which is the leg a real receiver actually experiences, on click-and-collect's
single leg and e-commerce's last-mile leg alike. A `FAILED` leg has
`delivery_date_key IS NULL` and is correctly excluded from the numerator
while still counted in the denominator, which is what
"failed delivery attempts... count in the denominator" needs — though this
generator has never produced a separate retry row for a failed leg (see
Limitations below), so that rule is satisfied only for the FAILED row
itself, not demonstrated against a real retry pair.

## `mart_operations` design

Three tables. Everything a KPI row needs (Shipments, On-Time Delivery %,
Perfect Order Rate %, Cost per Shipment, Cases, First Contact Resolution %,
Average Resolution Time, Cases per 1,000 Transactions) resolves through the
semantic layer directly from `app/main.py`. A mart table exists only where
the resolver's single-grouped-aggregate query can't produce the shape a
chart needs:

- **`operations_shipment_performance_by_warehouse_month`** — origin
  warehouse × destination type × month. Backs the Network Performance
  trend/by-warehouse charts and the Service Levels heatmap/throughput
  charts (filtering `destination_type` picks out the DC-to-store cut without
  a second table).
- **`operations_service_case_by_type_channel_month`** — case type × sales
  channel × month, with `resolution_hours_sum`/`closed_count` kept separate
  (not pre-divided) since Average Resolution Time is non-additive across any
  further grouping the app might do.
- **`operations_perfect_order_vs_sales_by_store_month`** — store × month,
  joining shipment performance for deliveries *to that store*
  (`destination_type = 'store'`) against `fact_sales_line`'s net sales for
  that store. No scale correction needed (unlike
  `hr_labour_cost_vs_sales_store_ops.sql`): both `fact_shipment` and
  `fact_sales_line` are scaled by the same profile factor.

### Why customer-service correlation stays at country grain, not this mart

`fact_service_case` has no `store_key` — `docs/domains/customer-service.md`
notes case-to-transaction linkage succeeds only ~71% of the time, too lossy
a join to attribute a case to a store reliably. The "operational failures vs.
sales" correlation this project ships (Incident Impact tab) is therefore the
logistics side only (perfect order rate vs. store sales, both directly
keyed by `store_key`). A country-grain cases-vs-sales view is resolvable
live through the semantic layer (`cases`/`net_sales` both support a
`geography.country` dimension) but wasn't built into this dashboard — kept
out to avoid diluting the one correlation view the data actually supports
cleanly.

## Carrier transit-time limitation (acceptance criterion)

`docs/domains/logistics.md`: "Two of six carriers provide only dispatch and
delivery events, so transit-time analysis is partial." `shipment.py`'s
`_CARRIERS` tuple already tracked a `full_tracking` boolean per carrier that
no code ever read. Surfaced in `app/main.py` as a small lookup (not a new
`dim_carrier` — `docs/catalogs/conformed-dimensions.md` keeps `carrier_id` a
degenerate attribute) alongside the avg-transit-days-by-carrier chart: the
leg-duration figure (dispatch → delivery) is valid for all six carriers
equally, since every carrier reports at least those two events; what the two
partial-tracking carriers (QuickShip Partners, RegionalFleet) cannot support
is a finer multi-stage transit breakdown, which this dashboard doesn't
attempt in the first place. The chart is shown for all six with a caption
stating the limitation, not hidden or gated.

## Limitations not fixed by this project

- **No retry row is ever generated for a `FAILED` leg.**
  `docs/domains/logistics.md`: "Failed delivery attempts create a new
  shipment row; the original keeps `status = 'FAILED'`." `shipment.py` has
  never implemented the retry side of this rule — a failed leg simply stays
  `FAILED`, no second row is generated. The on-time/perfect-order SQL is
  written to handle a retry correctly if one existed (both rows would count
  in the denominator, only the successful one in the numerator), but this
  is unverified against real retry data because none exists in this
  generator. Out of this project's scope to fix (a change to `shipment.py`'s
  generation logic, not its metric formulas).
- **`is_complete`/`is_undamaged` are synthetic, not measured** — see above.
  The resulting Perfect Order Rate % is internally consistent but should not
  be read as validated against any real-world benchmark.
- **Case-to-store correlation not built** — see mart design section above.
