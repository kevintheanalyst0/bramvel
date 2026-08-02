# KPI and Metric Catalog

**The only authoritative definition of every metric.** A dashboard, model or query
that computes a metric differently from this file is wrong.

Columns referenced here are defined in `docs/catalogs/conformed-dimensions.md`.

---

## Rules

1. Base measures are additive and stored. Ratios are never stored.
2. Every metric states its grain, its formula and its owning domain.
3. A metric has one name. Synonyms go in `docs/catalogs/glossary.md`.
4. Adding a metric requires updating this file in the same commit as the code.

---

## Sales

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Gross Sales | `SUM(gross_sales_amount_eur)` | Any | Before discount, before tax |
| Discount | `SUM(discount_amount_eur)` | Any | Includes promotional and loyalty discount |
| Net Sales | `SUM(net_sales_amount_eur)` | Any | **The headline revenue metric.** Excludes tax |
| Units Sold | `SUM(sold_quantity)` | Any | Net of returns when the period includes them |
| Cost of Goods Sold | `SUM(cost_amount_eur)` | Any | Standard cost at transaction date |
| Gross Profit | `Net Sales - Cost of Goods Sold` | Any | |
| Gross Margin % | `Gross Profit / NULLIF(Net Sales, 0)` | Any | Non-additive. Recompute at every level |
| Transactions | `COUNT(DISTINCT sales_transaction_key)` | Any | |
| Average Ticket | `Net Sales / NULLIF(Transactions, 0)` | Any | |
| Units per Transaction | `Units Sold / NULLIF(Transactions, 0)` | Any | |
| Lines per Transaction | `COUNT(sales_line_key) / NULLIF(Transactions, 0)` | Any | |
| Discount Rate % | `Discount / NULLIF(Gross Sales, 0)` | Any | |
| Promotional Sales Share % | `Net Sales WHERE promotion_key <> -2 / NULLIF(Net Sales, 0)` | Any | |
| Sales Growth % | `(Net Sales - Net Sales PY) / NULLIF(Net Sales PY, 0)` | Period | PY = same period, previous year |
| Like-for-Like Sales % | Same as Sales Growth, restricted to stores open in both periods with no format change | Store, period | Store must have ≥ 365 days trading at period start |
| Sales per m² | `Net Sales / selling_area_sqm` | Store, period | Store dimension attribute |
| Return Rate % | `Returned Units / NULLIF(Units Sold, 0)` | Any | |

## Inventory

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| On-Hand Units | `SUM(on_hand_quantity)` at the latest snapshot in period | SKU-location | Semi-additive: never sum across time |
| Inventory Value | `SUM(on_hand_quantity * standard_cost)` at snapshot | SKU-location | Semi-additive |
| Average Inventory Value | `AVG(Inventory Value)` across snapshots in period | Period | |
| Inventory Turnover | `Cost of Goods Sold / NULLIF(Average Inventory Value, 0)` | Period | Annualise by scaling to 365 days |
| Days of Inventory | `365 / NULLIF(Inventory Turnover, 0)` | Period | |
| Stockout Rate % | `SKU-location-days with on_hand_quantity = 0 / total SKU-location-days` | Period | Only active assortment |
| In-Stock Rate % | `1 - Stockout Rate` | Period | |
| Excess Inventory Value | `Inventory Value WHERE days_of_supply > 90` | SKU-location | |
| Shrinkage % | `SUM(shrinkage_amount_eur) / NULLIF(Net Sales, 0)` | Any | From `fact_inventory_movement`, type `SHRINK` |
| Sell-Through % | `Units Sold / NULLIF(Units Sold + On-Hand Units, 0)` | SKU, period | |

## Procurement

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Purchase Spend | `SUM(purchase_amount_eur)` | Any | Received quantity × unit cost |
| Purchase Orders | `COUNT(DISTINCT purchase_order_id)` | Any | |
| OTIF % | `PO lines delivered on time AND in full / total PO lines` | Period | On time = receipt ≤ promised date; in full = ≥ 98% of ordered qty. "Total PO lines" = status = RECEIVED only (EATP-010) |
| On-Time Delivery % (Purchase Orders) | `PO lines with receipt_date <= promised_date / total PO lines` | Period | Same RECEIVED-only scoping as OTIF % (EATP-010) |
| Fill Rate % | `SUM(received_quantity) / NULLIF(SUM(ordered_quantity), 0)` | Period | Same RECEIVED-only scoping as OTIF % (EATP-010) |
| Supplier Lead Time | `AVG(first_receipt_date - order_date)` in days | Supplier, period | Uses *first* receipt date (EATP-010) — see Contested definitions |
| Lead Time Variability | `STDDEV(first_receipt_date - order_date)` | Supplier, period | Same first-receipt-date basis as Supplier Lead Time |
| Purchase Price Variance | `SUM((actual_unit_cost - standard_unit_cost) * received_quantity)` | Any | |
| Supplier Concentration % | `Purchase Spend for top 10 suppliers / NULLIF(total Purchase Spend, 0)` | Period | |

## Finance

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Revenue | `Net Sales` | Any | Same definition. Do not redefine |
| Gross Margin % | Same as Sales | Any | One definition only |
| Operating Expenses | `SUM(amount_eur) WHERE account_type = 'OPEX'` | Any | From `fact_gl_entry` |
| EBITDA | `Gross Profit - Operating Expenses` | Period | Excludes depreciation and amortisation |
| EBITDA Margin % | `EBITDA / NULLIF(Revenue, 0)` | Period | |
| Budget Variance | `Actual - Budget` | Period, department | |
| Budget Variance % | `Budget Variance / NULLIF(ABS(Budget), 0)` | Period, department | |
| Days Payable Outstanding | `Accounts Payable / NULLIF(Cost of Goods Sold, 0) * 365` | Period | |
| Cash Conversion Cycle | `Days of Inventory + Days Sales Outstanding - Days Payable Outstanding` | Period | |

## Customer

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Active Customers | `COUNT(DISTINCT customer_key)` with a purchase in the last 90 days | Period | Excludes `-1` |
| Identification Rate % | `Transactions WHERE customer_key <> -1 / total Transactions` | Period | |
| Purchase Frequency | `Transactions / NULLIF(Active Customers, 0)` | Period | Identified only |
| Average Customer Value | `Net Sales identified / NULLIF(Active Customers, 0)` | Period | |
| Retention Rate % | `Customers active in both period and prior period / customers active in prior period` | Period | |
| Churn Rate % | `1 - Retention Rate` | Period | |
| Customer Lifetime Value | `Average Customer Value × Purchase Frequency × Expected Lifespan (years) × Gross Margin %` | Customer | Simple model, `status: blocked` in the semantic registry (no Expected Lifespan parameter exists). Refined model, with Expected Lifespan derived from observed churn instead of an invented parameter: `projects/EATP-012/src/clv/model.py` |
| Recency | `DATEDIFF('day', last_purchase_date, current_date)` | Customer | |

## Human Resources

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Headcount | `COUNT(DISTINCT employee_key)` at the latest snapshot in period | Period | Semi-additive |
| Full-Time Equivalent | `SUM(fte_ratio)` at snapshot | Period | Semi-additive |
| Turnover Rate % | `Leavers in period / NULLIF(Average Headcount, 0)` | Period | Annualise for periods under a year |
| Voluntary Turnover % | `Voluntary leavers / NULLIF(Average Headcount, 0)` | Period | |
| Average Tenure | `AVG(DATEDIFF('year', hire_date, snapshot_date))` | Period | |
| Absenteeism Rate % | `Absence days / NULLIF(scheduled working days, 0)` | Period | |
| Labour Cost Ratio % | `Total labour cost / NULLIF(Net Sales, 0)` | Period | |
| Sales per FTE | `Net Sales / NULLIF(Full-Time Equivalent, 0)` | Period | Store operations only |

## Logistics

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Shipments | `COUNT(DISTINCT shipment_id)` | Any | |
| On-Time Delivery % (Shipments) | `Shipments delivered <= promised_date / total shipments` | Period | Scoped to receiver-facing legs (`destination_type <> 'warehouse'`) — excludes the internal DC-to-RW hop, which has no external receiver and is always on time by construction (EATP-015) |
| Cost per Shipment | `SUM(freight_cost_eur) / NULLIF(Shipments, 0)` | Period | |
| Cost per Unit Shipped | `SUM(freight_cost_eur) / NULLIF(SUM(shipped_quantity), 0)` | Period | |
| Perfect Order Rate % | `Orders on time AND complete AND undamaged / total orders` | Period | Same receiver-facing scoping as On-Time Delivery % (Shipments). `complete`/`undamaged` are EATP-015 synthetic implementation-choice rates (97% / 98%) — no source system captures either signal |

## Customer Service

| Metric | Formula | Grain | Notes |
|---|---|---|---|
| Cases | `COUNT(DISTINCT service_case_key)` | Any | |
| First Contact Resolution % | `Cases closed at first contact / total cases` | Period | |
| Average Resolution Time | `AVG(closed_at - opened_at)` in hours | Period | Closed cases only |
| Cases per 1,000 Transactions | `Cases / NULLIF(Transactions, 0) * 1000` | Period | |

---

## Contested definitions — settled

These caused conflicts in the previous repository. Settled here, once.

| Term | Ruling |
|---|---|
| "Sales" | Always Net Sales in EUR, excluding tax. Never gross, never local currency |
| "Margin" | Always Gross Margin %, computed from Net Sales and COGS |
| "Revenue" (Finance) | Identical to Net Sales. Not a separate metric |
| "Customer" | Identified customer only. `customer_key = -1` is excluded from all customer metrics |
| "Active" | Purchased within the last 90 days |
| "Turnover" | Inventory Turnover in the Inventory domain; employee Turnover Rate in HR. Never abbreviated |
| "On-Time Delivery %" | Two distinct metrics, not one shared definition like Revenue/Gross Margin % above: `On-Time Delivery % (Purchase Orders)` in Procurement and `On-Time Delivery % (Shipments)` in Logistics. Found reusing the bare name for both during EATP-002; disambiguated here rather than merged, since the two measure different things (PO lines vs. shipments) on different grains |
| "Receipt date" (Procurement) | Two distinct dates on the same fact line, not one: OTIF / On-Time Delivery % / Fill Rate % evaluate a line at its *last* receipt (`fact_purchase_order_line.receipt_date_key`) — docs/domains/procurement.md: "A line receiving multiple partial deliveries is evaluated at final receipt." Supplier Lead Time / Lead Time Variability use the *first* receipt (`first_receipt_date_key`) — same doc: "Lead time is measured from order date to first receipt date." Found conflated during EATP-002/003 (both lead time metrics were joined on the last-receipt column); fixed in EATP-010, which also added the `first_receipt_date_key` column this split requires |
