# EATP-006 — Issue Log

Regenerated automatically by `run_scorecard.py` — last run 2026-07-31T00:42:12.370861+00:00. Every threshold breach the scorecard finds is listed here; do not hand-edit, the next run overwrites this file. See docs/engineering/data-quality.md for the thresholds and docs/engineering/synthetic-data.md for the generator's documented defect rates.

## Open (5)

| Table | Domain | Dimension | Severity | Score | Owner | Detail |
|---|---|---|---|---|---|---|
| fact_employee_snapshot | People | referential_integrity | error | 83.33 | People | geography_key = -1 for 29.6514% of rows, unexplained; (also carries a documented gap in store_key, already Accepted-grade on its own) |
| fact_goods_receipt | Procurement | referential_integrity | error | 100.00 | Procurement | product_key = -1 for 0.0012% of rows, unexplained |
| fact_inventory_movement | Inventory | referential_integrity | error | 99.95 | Inventory | product_key = -1 for 0.1395% of rows, unexplained; store_key = -1 for 0.0984% of rows, unexplained; warehouse_key = -1 for 0.0984% of rows, unexplained |
| fact_inventory_snapshot | Inventory | referential_integrity | error | 100.00 | Inventory | product_key = -1 for 0.0001% of rows, unexplained |
| fact_service_case | Customer | referential_integrity | error | 76.45 | Customer | customer_key = -1 for 55.7336% of rows, unexplained; geography_key = -1 for 55.7336% of rows, unexplained; (also carries a documented gap in sales_channel_key, already Accepted-grade on its own) |

## Accepted — known, out-of-scope defect (4)

Fully explained by a documented, deliberate generator defect or modelling default. EATP-006's charter puts "removing the generator's deliberate defects" and "fixing the underlying data" out of scope — these stay Accepted, not Open, until the owning project's charter changes.

| Table | Dimension | Severity | Score | Explanation |
|---|---|---|---|---|
| fact_return_line | referential_integrity | error | 94.47 | customer_key: Inherits the original sale's customer_key — same root cause as fact_sales_line above. |
| fact_sales_line | referential_integrity | error | 94.75 | customer_key: -1 for ~38% of lines by design — docs/engineering/synthetic-data.md, 'Missing customer identification, 38%, POS transactions'. promotion_key: -1 (Unknown) whenever is_promotional is true (~14% of lines, matching the documented promotion rate in docs/engineering/synthetic-data.md) because dim_promotion has no real promotion records yet — docs/catalogs/conformed-dimensions.md, dim_promotion note: 'no source system generates promotion records... holds only its special members'. |
| fact_sales_transaction | referential_integrity | error | 92.46 | customer_key: Inherits fact_sales_line's ~38% missing-customer-identification rate (a transaction is unidentified iff all its lines are) — see fact_sales_line above. |
| fact_shipment | referential_integrity | error | 92.35 | customer_key: Inherits the original sale's customer_key for customer-destination legs (store/warehouse-destination legs carry -2, not -1) — same root cause as fact_sales_line above; the rate differs because it's measured over a different subset. |

