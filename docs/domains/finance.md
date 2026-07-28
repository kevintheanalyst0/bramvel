# Finance Domain

Financial recording and control: the general ledger, payables, budget and profitability.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Revenue recognition** — sales are posted to the ledger daily by store and channel
- **Cost posting** — cost of goods sold, operating expenses and payroll are posted by department
- **Accounts payable** — supplier invoices are approved, scheduled and paid
- **Budgeting** — annual budget by department and cost centre, revised quarterly
- **Close** — monthly close producing the P&L by business unit and country

## Source systems

ERP (general ledger, payables, budget), POS and E-commerce (revenue), HRIS (payroll).

## Fact tables

| Table | Grain |
|---|---|
| `fact_gl_entry` | One journal line |
| `fact_ap_invoice` | One supplier invoice, accumulating |

## Dimensions used

`date`, `supplier`, `store`, `warehouse`, `geography`, `currency`, `department`

## Metrics owned

Revenue, Gross Margin %, Operating Expenses, EBITDA, EBITDA Margin %, Budget Variance, Budget Variance %, Days Payable Outstanding, Cash Conversion Cycle

## Business rules

- Revenue in Finance is identical to Net Sales in Sales. There is one definition and Sales owns it.
- The reporting currency is EUR. Local amounts convert at the transaction-date rate, never the period-end rate.
- Fiscal periods equal calendar months. The fiscal year is the calendar year.
- The ledger balances by design: total debits equal total credits per journal, enforced by test.
- Intercompany transactions between country entities are eliminated at group level and flagged `is_intercompany`.
- EBITDA excludes depreciation and amortisation, identified by account type, not by department.
- Budget exists at department-month grain only. Do not present budget variance below that grain.
- Prior periods are restated only through an explicit adjustment journal, never by editing history.

## Known issues

- Month-end close takes six working days, so the current month is always incomplete before D+6.
- Store-level profitability requires allocating central overhead, and the allocation basis is not documented in the source.
- Budget is loaded once per quarter, so mid-quarter variance compares against a stale plan.

## Related projects

EATP-011 Financial Intelligence, EATP-014 Executive Dashboard Platform
