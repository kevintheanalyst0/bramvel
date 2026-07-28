# Inventory Domain

Stock position and movement across 434 locations: what is where, what moved, what was lost.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Receipt** — goods arrive from a supplier or an upstream location and increase stock
- **Issue** — stock decreases through sale, transfer or write-off
- **Transfer** — stock moves between locations, decreasing one and increasing another
- **Cycle count** — a physical count produces an adjustment against the system position
- **Replenishment** — a location's stock is topped up from an upstream location on a min/max rule
- **Weekly snapshot** — the position of every active SKU-location is recorded

## Source systems

WMS (warehouse positions and movements), ERP (valuation, standard cost), POS (store depletion).

## Fact tables

| Table | Grain |
|---|---|
| `fact_inventory_snapshot` | One SKU, one location, one week |
| `fact_inventory_movement` | One stock movement |

## Dimensions used

`date`, `product`, `supplier`, `store`, `warehouse`, `geography`, `currency`

## Metrics owned

On-Hand Units, Inventory Value, Average Inventory Value, Inventory Turnover, Days of Inventory, Stockout Rate %, In-Stock Rate %, Excess Inventory Value, Shrinkage %, Sell-Through %

## Business rules

- On-Hand Units and Inventory Value are **semi-additive**. Never sum them across time — take the latest snapshot or an average.
- Snapshots are taken every Sunday at 23:59 local time for the location.
- Inventory is valued at standard cost, not at last purchase price. Standard cost is revised quarterly.
- A stockout requires the SKU to be in the location's active assortment. A SKU never ranged at that location is not a stockout.
- Movement types are fixed: `RECEIPT`, `SALE`, `TRANSFER_IN`, `TRANSFER_OUT`, `ADJUSTMENT`, `SHRINK`, `RETURN_IN`, `WRITE_OFF`.
- A transfer generates two movement rows — `TRANSFER_OUT` and `TRANSFER_IN` — which must reconcile within the transit window (max 5 days).
- Negative on-hand is impossible in the warehouse. Source negatives are corrected to zero and logged as a data quality exception.
- Fresh categories are cross-docked and hold no snapshot position at distribution centres.

## Known issues

- In-transit stock between a DC and a store belongs to neither location during the transit window, so network totals dip briefly.
- Cycle counts are not uniform: hypermarkets count monthly, express stores quarterly, so accuracy is not comparable across formats.
- Shrinkage is only detected at count, so it is recognised in the count period rather than when it occurred.

## Related projects

EATP-009 Inventory Intelligence, EATP-017 Demand Prediction, EATP-019 Inventory Optimization
