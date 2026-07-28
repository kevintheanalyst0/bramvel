# Sales Domain

Everything that generates revenue: in-store transactions, e-commerce orders, returns, promotions and pricing at the point of sale.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Store checkout** — POS captures a receipt with one or more lines, payment, and optional loyalty identification
- **E-commerce order** — basket confirmed, payment authorised, order fulfilled from a DC or a store (click and collect)
- **Return** — a previously sold line is returned, refunded and returned to stock or written off
- **Promotion execution** — a mechanic is applied at line or basket level, discount recorded separately from price
- **Price change** — base price updated per SKU, per country, effective from a date

## Source systems

POS (in-store), E-commerce platform (online), CRM (loyalty identification), ERP (product and price master).

## Fact tables

| Table | Grain |
|---|---|
| `fact_sales_transaction` | One receipt or order |
| `fact_sales_line` | One line of one transaction |
| `fact_return_line` | One returned line |
| `fact_promotion_coverage` | One SKU, store, promotion, day (factless) |

## Dimensions used

`date`, `product`, `customer`, `store`, `warehouse`, `employee`, `geography`, `sales_channel`, `promotion`, `currency`

## Metrics owned

Net Sales, Gross Sales, Discount, Units Sold, Gross Profit, Gross Margin %, Transactions, Average Ticket, Units per Transaction, Discount Rate %, Promotional Sales Share %, Sales Growth %, Like-for-Like Sales %, Sales per m², Return Rate %

## Business rules

- Net Sales excludes tax in every country. Tax is stored separately and never included in revenue.
- A transaction with `customer_key = -1` is valid and counts in all sales metrics. It is excluded only from customer metrics.
- Returns are stored in `fact_return_line`, never as negative rows in `fact_sales_line`.
- A return is attributed to the **return date**, not the original sale date. Original-sale attribution is available through `original_sales_line_key`.
- Discount is always recorded as a positive amount and subtracted. Never store a reduced price without the discount component.
- Click and collect is `sales_channel = 'Click&Collect'` with `store_key` set to the collection store and `warehouse_key = -2`.
- Employee-attributed sales apply to assisted-sale categories only. Elsewhere `employee_key = -2`.
- A store enters like-for-like comparison after 365 continuous trading days and leaves it permanently on format change or refurbishment exceeding 30 days.
- Gift cards are not revenue at sale. Revenue is recognised on redemption.

## Known issues

- 38% of store transactions are unidentified — customer analysis on store data is structurally incomplete.
- E-commerce and CRM assign different customer identifiers to the same person. Resolution is EATP-005's job.
- 0.8% of POS transactions arrive 1–3 days late, so any day's figures may move until D+3.

## Related projects

EATP-008 Sales Intelligence, EATP-016 Sales Forecasting, EATP-020 Pricing Optimization
