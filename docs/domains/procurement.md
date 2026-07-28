# Procurement Domain

Buying goods for resale: suppliers, purchase orders, receipts, supplier performance and purchase cost.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Requisition** — a replenishment need is raised, automatically or manually
- **Purchase order** — an order is placed with a supplier with an agreed price and promised date
- **Goods receipt** — the supplier delivers; quantity and quality are recorded against the order
- **Invoice verification** — the supplier invoice is matched three-way against order and receipt
- **Supplier evaluation** — delivery reliability, quality and price competitiveness are scored

## Source systems

ERP (orders, invoices, supplier master), WMS (receipts), Supplier Portal (confirmations).

## Fact tables

| Table | Grain |
|---|---|
| `fact_purchase_order_line` | One PO line, accumulating through its lifecycle |
| `fact_goods_receipt` | One received line |
| `fact_ap_invoice` | One supplier invoice, accumulating |

## Dimensions used

`date` (order, promised, receipt), `product`, `supplier`, `employee`, `warehouse`, `geography`, `currency`, `department`

## Metrics owned

Purchase Spend, Purchase Orders, OTIF %, On-Time Delivery %, Fill Rate %, Supplier Lead Time, Lead Time Variability, Purchase Price Variance, Supplier Concentration %

## Business rules

- `fact_purchase_order_line` is an accumulating snapshot: one row per line, updated as it moves through order → confirmation → receipt → invoice.
- On time means `receipt_date <= promised_date`. Early delivery is on time. There is no early penalty.
- In full means received quantity ≥ 98% of ordered quantity. Over-delivery above 105% is a data quality exception.
- OTIF requires both conditions on the same line. A line is never partially OTIF.
- A line receiving multiple partial deliveries is evaluated at final receipt, using the last receipt date.
- Lead time is measured from order date to first receipt date, in calendar days including weekends.
- Purchase Price Variance uses the standard cost in force on the order date, not the receipt date.
- Cancelled lines are excluded from all performance metrics but retained in the fact with `status = 'CANCELLED'`.

## Known issues

- Promised dates are renegotiated in about 6% of orders without the original being retained, which flatters on-time performance.
- Three-way matching tolerances differ by country, so invoice variance is not directly comparable across markets.
- Roughly 40 suppliers account for a large share of spend and are structurally different from the long tail.

## Related projects

EATP-010 Procurement Intelligence, EATP-015 Operational Performance Analytics
