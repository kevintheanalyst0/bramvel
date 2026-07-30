# Business Parameters

**Authoritative source for every number in this repository.**

Never invent a figure. If a number you need is not here, ask Kevin and add it.
Code reads these values from `bramvel_platform/lib/parameters.py`, which mirrors this file.

---

## Corporate

| Parameter | Value |
|---|---|
| Founded | 1994 |
| Headquarters | Barcelona, Spain |
| Reporting currency | EUR |
| Fiscal year | Calendar year, 1 January to 31 December |
| Week convention | ISO 8601, weeks start Monday |
| Employees | 31,400 |
| Suppliers (active) | 2,840 |

## Geography

| Country | Code | Currency | Stores | Entered |
|---|---|---|---|---|
| Spain | ES | EUR | 168 | 1994 |
| Portugal | PT | EUR | 61 | 1999 |
| France | FR | EUR | 74 | 2004 |
| Mexico | MX | MXN | 58 | 2011 |
| Colombia | CO | COP | 29 | 2016 |
| Chile | CL | CLP | 22 | 2018 |
| **Total** | | | **412** | |

## Network

| Asset | Count |
|---|---|
| Stores — Bramvel Hyper | 48 |
| Stores — Bramvel Market | 214 |
| Stores — Bramvel Express | 150 |
| Distribution centres | 8 |
| Regional warehouses | 14 |
| Total stock-holding locations | 434 |

## Departments

| Group | Count | Basis |
|---|---|---|
| Corporate | 42 | Split across the 6 business units |
| Distribution centres | 24 | 8 DCs × 3 (receiving, storage, dispatch) |
| Regional warehouses | 28 | 14 warehouses × 2 (receiving, distribution) |
| Store operations | 86 | Grouped by country and format, not one per store |
| **Total** | **180** | |

Fixed cardinality at every scale profile, like the rest of the network.

## Assortment

| Parameter | Value |
|---|---|
| Active SKUs | 68,000 |
| Categories | 12 |
| Subcategories | 340 |
| Brands | 4,100 |
| Private label share of SKUs | 22% |

Categories: Fresh Food, Grocery, Frozen, Beverages, Dairy, Bakery, Health & Beauty,
Household, Baby, Pet, Home & Living, General Merchandise.

## Commercial performance (FY2025)

| Parameter | Value |
|---|---|
| Net revenue | EUR 8.40 B |
| Gross margin | 24.8% |
| EBITDA margin | 6.9% |
| Store transactions | 209,000,000 / year |
| Store average ticket | EUR 33.00 |
| Store revenue | EUR 6.897 B |
| E-commerce orders | 21,000,000 / year |
| E-commerce average order value | EUR 72.00 |
| E-commerce revenue | EUR 1.512 B |
| E-commerce share of revenue | 18.0% |
| Average lines per store transaction | 4.7 |
| Average lines per e-commerce order | 3.2 |
| Total sales lines | 1,049,500,000 / year |
| Return rate (units) | 1.4% store, 6.8% e-commerce |

## Customers

| Parameter | Value |
|---|---|
| Loyalty members | 11,300,000 |
| Transactions with identified customer | 62% |
| Active members (purchased in last 90 days) | 41% |

## Operations

| Parameter | Value |
|---|---|
| Inventory turnover | 9.2 / year |
| Average days of inventory | 39.7 |
| Purchase orders issued | 1,240,000 / year |
| On-time in-full (OTIF) supplier delivery | 91.4% |
| Stockout rate (store, SKU-day) | 3.1% |
| Shrinkage as % of revenue | 1.6% |

## Data history

| Parameter | Value |
|---|---|
| History start | 2021-01-01 |
| History end | 2025-12-31 |
| Years of history | 5 |
| Current date for analysis | 2025-12-31 |

Growth applied across the history: revenue +6.2% per year, e-commerce share rising
from 11% (2021) to 18% (2025).

---

## Scale profiles

The figures above describe the **business narrative**. Generating them at full
volume is neither possible nor necessary on a single machine, so all synthetic data
is generated at a documented scale factor.

| Profile | Factor | Customers | Purpose |
|---|---|---|---|
| `test` | 0.0001 | 1,000 | CI, unit tests |
| `dev` | 0.001 | 15,000 | **Default.** All development work |
| `demo` | 0.01 | 120,000 | Portfolio showcase, dashboards |
| `full` | 1.0 | 11,300,000 | Narrative only. Never generated. |

### Scaling rule

The factor applies to **fact rows and customers only**. All other dimensions keep
full cardinality — 412 stores, 68,000 SKUs, 31,400 employees, 2,840 suppliers — at
every profile. This keeps dimensional analysis realistic while keeping fact volumes
manageable.

### Expected row counts at `dev` (0.001)

Measured from the actual generator output (`--profile dev --seed 20250101`),
corrected by EATP-001 from the original planning estimates below, which
undershot or overshot the generator's real behaviour by up to 3x on some
tables (`fact_inventory_movement` in particular). Recorded here per the "fix
the other before continuing" rule rather than left to silently disagree.

| Table | Rows / year | Total (5 years) |
|---|---|---|
| `fact_sales_line` | 959,041 | 4,795,205 |
| `fact_sales_transaction` | 208,462 | 1,042,309 |
| `fact_inventory_snapshot` (weekly) | 1,942,161 | 9,710,807 |
| `fact_inventory_movement` | 3,106,579 | 15,532,894 |
| `fact_purchase_order_line` | 239,096 | 1,195,478 |
| `fact_gl_entry` | 594,461 | 2,972,303 |
| `fact_employee_snapshot` (monthly, unscaled) | 381,230 | 1,906,152 |
| **Total** | | **≈ 37,155,148** |

Approximate size on disk: 1.8 GB in PostgreSQL, 400 MB in DuckDB (compressed) —
this estimate predates the correction above and has not been re-measured.

<details>
<summary>Original planning estimates (superseded)</summary>

| Table | Rows / year | Total (5 years) |
|---|---|---|
| `fact_sales_line` | 1,050,000 | 5,250,000 |
| `fact_sales_transaction` | 230,000 | 1,150,000 |
| `fact_inventory_snapshot` (weekly) | 1,800,000 | 9,000,000 |
| `fact_inventory_movement` | 1,100,000 | 5,500,000 |
| `fact_purchase_order_line` | 240,000 | 1,200,000 |
| `fact_gl_entry` | 900,000 | 4,500,000 |
| `fact_employee_snapshot` (monthly, unscaled) | 377,000 | 1,885,000 |
| **Total** | | **≈ 28,500,000** |

</details>

Every reported figure in a dashboard or model built at `dev` scale must state the
profile it was generated at. Never present scaled figures as the EUR 8.4 B narrative.
