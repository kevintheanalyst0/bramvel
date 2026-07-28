# Bramvel Retail Group

Narrative context. For any number, use `docs/business/parameters.md` instead.

---

## Identity

Bramvel Retail Group is a fictional multinational omnichannel food and general
merchandise retailer, founded in 1994 in Barcelona, Spain. It operates physical
stores, an e-commerce platform, and its own distribution network across six
countries in Southern Europe and Latin America.

Bramvel exists to provide a single, coherent, realistic enterprise context for the
26 EATP projects. Every project belongs to the same company and shares the same
data, definitions and history.

## Business model

Three store formats serve different missions:

| Format | Mission | Typical basket |
|---|---|---|
| Bramvel Hyper | Weekly stock-up shop, full assortment including general merchandise | Large, planned |
| Bramvel Market | Neighbourhood supermarket, food-led | Medium, mixed |
| Bramvel Express | Convenience, urban, extended hours | Small, immediate |

E-commerce operates in two modes: home delivery from dedicated fulfilment areas
inside distribution centres, and click-and-collect from stores.

Supply runs through eight distribution centres and fourteen regional warehouses.
Fresh categories are cross-docked; ambient and general merchandise are stocked.

## Organisation

Executive Committee: CEO, COO, CFO, CCO, CIO, CHRO, CSCO.

Business units: Commercial, Operations, Supply Chain, Finance, Information
Technology, Human Resources.

The Data & Analytics department sits inside Information Technology and owns the
Enterprise Data Warehouse, business intelligence, data governance and AI.

## Source systems

| System | Owns | Feeds |
|---|---|---|
| ERP (SAP-like) | Finance, procurement, product master, vendor master | Finance, Procurement, Inventory |
| POS | In-store transactions | Sales |
| E-commerce platform | Online orders, web behaviour | Sales, Customer |
| CRM | Customer master, loyalty, campaigns | Customer, Sales |
| WMS | Warehouse operations, stock positions | Inventory, Logistics |
| TMS | Shipments, routes, carriers | Logistics |
| HRIS | Employees, payroll, org structure | Human Resources |

All seven are simulated. See `docs/engineering/synthetic-data.md`.

## The EATP programme

The Enterprise Analytics Transformation Program modernises Bramvel's analytical
capability in four waves:

| Wave | Category | Projects |
|---|---|---|
| 1 | Enterprise Data Platform | Warehouse, semantic layer, catalogs, MDM, quality, lineage |
| 2 | Business Intelligence | Domain intelligence and executive reporting |
| 3 | Advanced Analytics | Forecasting, segmentation, optimisation |
| 4 | Artificial Intelligence | Copilots, natural language analytics, decision support |

Each wave depends on the previous one. See `roadmap/ROADMAP.md`.

## Known business problems

These are the problems the platform exists to solve. Projects should reference them.

| Problem | Impact |
|---|---|
| Reporting is fragmented across departments | The same metric returns different values by source |
| Forecast accuracy is poor in fresh categories | Waste and stockouts |
| Inventory is unbalanced across the network | Capital tied up in slow movers, gaps in fast movers |
| Promotional effectiveness is not measured | Margin erosion with unclear return |
| Customer view is split between CRM and e-commerce | No single customer identity |
| Executive reporting is manual and slow | Monthly cycle, no self-service |
| Supplier performance is not systematically tracked | Late deliveries absorbed silently |
