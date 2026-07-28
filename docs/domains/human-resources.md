# Human Resources Domain

The workforce: headcount, cost, movement, and the productivity of store and warehouse operations.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Hire** — an employee joins, is assigned a position, grade, department and location
- **Movement** — promotion, transfer, grade change or contract change
- **Payroll** — monthly compensation is calculated and posted to the ledger
- **Absence** — planned and unplanned absence is recorded against scheduled days
- **Leave** — an employee exits, voluntarily or otherwise
- **Monthly snapshot** — the position of every active employee is recorded

## Source systems

HRIS (employee master, payroll, absence, org structure), ERP (labour cost posting).

## Fact tables

| Table | Grain |
|---|---|
| `fact_employee_snapshot` | One employee, one month |

## Dimensions used

`date`, `employee`, `store`, `warehouse`, `geography`, `currency`, `department`

## Metrics owned

Headcount, Full-Time Equivalent, Turnover Rate %, Voluntary Turnover %, Average Tenure, Absenteeism Rate %, Labour Cost Ratio %, Sales per FTE

## Business rules

- Headcount and FTE are **semi-additive**. Never sum across months — take the latest snapshot or an average.
- Headcount counts people; FTE weights by contracted hours. A half-time employee is 1 headcount and 0.5 FTE.
- Position and grade are Type 2 attributes of `dim_employee`, so historical analysis reflects the role held at the time.
- Turnover is annualised when the period is shorter than a year. Always state the period.
- Seasonal contracts are included in headcount while active. December headcount is structurally inflated — compare like periods.
- `fact_employee_snapshot` is generated at full cardinality regardless of scale profile, because 31,400 rows per month is small.
- Individual compensation is never exposed below department-month aggregate.

## Known issues

- Store employees can be assigned to more than one location in a month; the snapshot uses the primary assignment only.
- Absence recording is less complete in Latin American markets, so absenteeism is understated there.
- Contractor labour is not in HRIS but appears in the ledger, so labour cost exceeds what headcount explains.

## Related projects

EATP-013 Human Resources Intelligence
