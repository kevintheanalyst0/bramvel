# Customer Domain

Who buys, how often, through which channel, and how their relationship with Bramvel develops.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Registration** — a customer joins the loyalty programme in store, on the web or in the app
- **Identification** — a loyalty card or account is presented at checkout, linking the transaction to a customer
- **Earning and redemption** — loyalty points accrue on purchase and are redeemed as discount
- **Campaign** — a segment is targeted with an offer through email, app or direct mail
- **Consent management** — marketing and profiling permissions are recorded and respected

## Source systems

CRM (customer master, loyalty, campaigns), E-commerce platform (accounts, behaviour), POS (identification at checkout).

## Fact tables

| Table | Grain |
|---|---|
| `fact_sales_line` | Shared with Sales, filtered to identified customers |
| `fact_service_case` | One customer service case |

## Dimensions used

`date`, `product`, `customer`, `store`, `geography`, `sales_channel`, `promotion`

## Metrics owned

Active Customers, Identification Rate %, Purchase Frequency, Average Customer Value, Retention Rate %, Churn Rate %, Customer Lifetime Value, Recency

## Business rules

- Every customer metric excludes `customer_key = -1`. Unidentified transactions are never counted as a customer.
- Active means at least one purchase in the trailing 90 days from the analysis date.
- A customer belongs to the country of their registration, not the country of their most recent purchase.
- Customers without marketing consent are excluded from campaign targeting but included in analytical aggregates.
- A customer deleted under a data subject request is replaced by an anonymised member; their transactions remain, reattributed to `customer_key = -1`.
- Loyalty tier is a Type 2 attribute of `dim_customer` — historical analysis uses the tier in force at transaction date.
- Household grouping is not modelled. One customer is one individual.

## Known issues

- 3.2% of customers exist as duplicates between CRM and e-commerce registration; resolution is EATP-005's deliverable.
- Identification rate varies from 78% in hypermarkets to 41% in express, so customer analysis is biased toward large-format shoppers.
- Web behavioural data exists only from 2023 onward, unlike transactional history which starts in 2021.

## Related projects

EATP-012 Customer Intelligence, EATP-018 Customer Segmentation, EATP-025 Intelligent Recommendations
