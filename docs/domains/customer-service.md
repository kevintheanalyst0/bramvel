# Customer Service Domain

Handling customer contact after purchase: enquiries, complaints, returns support and resolution.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Case creation** — a customer contacts through phone, email, app or in store
- **Triage** — the case is classified by type and priority
- **Resolution** — the case is resolved, escalated or refunded
- **Closure** — the case is closed and satisfaction optionally captured

## Source systems

CRM (cases, interactions), E-commerce platform (order enquiries), POS (in-store returns).

## Fact tables

| Table | Grain |
|---|---|
| `fact_service_case` | One case, accumulating through its lifecycle |

## Dimensions used

`date` (opened, closed), `product`, `customer`, `employee`, `store`, `geography`, `sales_channel`

## Metrics owned

Cases, First Contact Resolution %, Average Resolution Time, Cases per 1,000 Transactions

## Business rules

- Case types are fixed: `DELIVERY`, `PRODUCT_QUALITY`, `RETURN`, `BILLING`, `LOYALTY`, `OTHER`.
- Resolution time counts calendar hours from open to close, including nights and weekends.
- First contact resolution requires closure within the first interaction. Any follow-up disqualifies it.
- A reopened case keeps the original key and increments `reopen_count`. It is not a new case.
- Cases are attributed to the transaction they relate to when identifiable, otherwise `sales_transaction_key = -1`.

## Known issues

- In-store complaints are frequently resolved without a case being logged, so store service volume is understated.
- Satisfaction is captured on roughly 22% of closed cases, self-selected toward extremes.
- Case-to-transaction linkage succeeds in about 71% of cases.

## Related projects

EATP-012 Customer Intelligence, EATP-015 Operational Performance Analytics
