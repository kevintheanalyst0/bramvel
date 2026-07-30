# Documentation Index

Every document, with a one-line description. **Read this to decide what to open —
opening a file to find out whether you need it defeats the purpose.**

Charters tell you what to read for a project. This index is for when you genuinely
need to look something up outside a charter.

---

## Governance — how work is done

| File | Contains |
|---|---|
| `governance/methodology.md` | The six phases of a project, with exit conditions and the closure checklist |
| `governance/standards.md` | Code style, test requirements, quality commands, git conventions |
| `governance/stack.md` | Approved technologies, versions, and what is explicitly not standard |
| `governance/design-system.md` | Colors, typography, spacing and component patterns for every interface |
| `governance/visualization-guide.md` | Which visualization each project uses and why |

## Business — what Bramvel is

| File | Contains |
|---|---|
| `business/company.md` | Narrative: business model, organisation, source systems, known problems |
| `business/parameters.md` | **Every number.** Stores, SKUs, revenue, rates, history, scale profiles |

## Architecture — how the platform is built

| File | Contains |
|---|---|
| `architecture/platform.md` | The six layers, rules between them, and which project owns each |
| `architecture/warehouse.md` | Grain, keys, SCD types, fact types, additivity, currency, late data |
| `architecture/bus-matrix.md` | Which conformed dimensions each business process uses |
| `architecture/physical.md` | Real services, ports, paths, databases, environment variables, startup |

## Domains — business rules per area

| File | Contains |
|---|---|
| `domains/sales.md` | Sales processes, rules, known issues |
| `domains/inventory.md` | Stock position and movement rules |
| `domains/procurement.md` | Purchasing and supplier performance rules |
| `domains/finance.md` | Ledger, budget and close rules |
| `domains/customer.md` | Loyalty, identification and consent rules |
| `domains/human-resources.md` | Workforce, cost and turnover rules |
| `domains/logistics.md` | Shipment and delivery rules |
| `domains/customer-service.md` | Case handling rules |

Each domain file states its processes, source systems, fact tables, dimensions,
metric names, **business rules** and **known issues**. It never repeats a formula.

## Engineering — technical standards

| File | Contains |
|---|---|
| `engineering/naming.md` | Identifier rules for database, Python, files and APIs |
| `engineering/etl.md` | Layer rules, materialisation, incremental strategy, error handling |
| `engineering/data-quality.md` | Test requirements, thresholds, severity, reconciliation |
| `engineering/synthetic-data.md` | How source data is generated, what patterns and defects it contains |

## Catalogs — lookup tables

These are structured so you can read one row without reading the file.

| File | Contains |
|---|---|
| `catalogs/conformed-dimensions.md` | **The only** definition of 12 dimensions and 13 fact tables |
| `catalogs/kpi-catalog.md` | **The only** definition of every metric formula |
| `catalogs/glossary.md` | Business terms and approved abbreviations |

## Decisions

| File | Contains |
|---|---|
| `adr/INDEX.md` | All ADRs with status |
| `adr/ADR-0XX-*.md` | One architectural decision each, with alternatives and trade-offs |

---

## Rules for this index

- Every new document under `docs/` is added here in the same commit.
- One line per document. If one line cannot describe it, the document does too much.
- If two documents would need the same description, one of them should not exist.
