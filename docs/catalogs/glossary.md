# Glossary

Business terms and approved abbreviations. Any abbreviation used in an identifier
must appear here.

---

## Business terms

| Term | Definition |
|---|---|
| ABC classification | SKU segmentation by cumulative revenue contribution: A up to 80% of cumulative Net Sales, B up to 95%, C the remainder. EATP-009 design decision (no formula in the KPI catalog); see `projects/EATP-009/docs/model.md` |
| Assortment | The set of SKUs available for sale at a given location |
| Basket | The set of lines in one transaction |
| Click and Collect | Ordered online, collected in store. A sales channel, fulfilled by a store |
| Cross-dock | Goods received and shipped without being stocked |
| Cycle service level | The target probability of not stocking out within one protection interval. Differentiated by ABC class (A 98%, B 95%, C 90%) — EATP-019 design decision, no formula in the KPI catalog; see `projects/EATP-019/src/policy/service_level.py` |
| Delisting | Permanent removal of a SKU from the assortment |
| Fresh | Categories with short shelf life: produce, meat, fish, bakery |
| Like-for-like | Comparison restricted to stores trading in both periods without format change |
| Own brand / Private label | Products sold under a Bramvel brand |
| Planogram | The physical layout of products on a shelf |
| Protection interval | The time a reorder must cover before the next replenishment arrives — review period and transit time combined. EATP-019 measures it empirically per SKU-store from `TRANSFER_IN` gaps rather than assuming a fixed lead time; see `projects/EATP-019/src/policy/lead_time.py` |
| Reorder point | The on-hand level that triggers a replenishment order — expected demand over the protection interval plus safety stock. Under EATP-019's periodic-review policy this equals the order-up-to level |
| Replenishment | Restocking a location from an upstream location |
| Safety stock | The buffer held above expected demand to absorb demand and protection-interval variability at a target service level (King's formula) — EATP-019, `projects/EATP-019/src/policy/formula.py` |
| Shrinkage | Inventory loss from theft, damage or spoilage |
| SKU | Stock Keeping Unit. The lowest sellable product identifier |
| Sell-through | Proportion of received stock that has been sold |
| Stockout | Zero sellable stock for an active SKU at a location |
| Store format | Hyper, Market or Express |
| Ticket | One completed sales transaction |

## Organisational

| Term | Meaning |
|---|---|
| EATP | Enterprise Analytics Transformation Program |
| Business unit | Commercial, Operations, Supply Chain, Finance, IT, HR |
| DC | Distribution Centre |
| RW | Regional Warehouse |

## Approved abbreviations

Only these may appear in identifiers.

| Abbreviation | Expansion |
|---|---|
| `ap` | Accounts Payable |
| `ar` | Accounts Receivable |
| `avg` | Average |
| `cogs` | Cost of Goods Sold |
| `dc` | Distribution Centre |
| `eur` | Euro |
| `fte` | Full-Time Equivalent |
| `gl` | General Ledger |
| `id` | Identifier |
| `otif` | On Time In Full |
| `po` | Purchase Order |
| `pos` | Point of Sale |
| `qty` | Quantity |
| `mdm` | Master Data Management |
| `sku` | Stock Keeping Unit |
| `ytd` | Year to Date |

## Technical

| Term | Meaning |
|---|---|
| Blocking | Grouping records by a cheap key (country, surname initial) before scoring similarity, so a matching engine compares candidates only within a block instead of every record against every other (EATP-005) |
| Conformed dimension | A dimension shared identically across fact tables |
| Crosswalk | The audit table mapping every source record touched by a match to its golden record, with the method and confidence that found it (EATP-005) |
| Degenerate dimension | A dimension attribute stored on the fact with no dimension table |
| Golden record | The single surviving version of an entity after MDM matching and survivorship resolve every duplicate into one canonical record (EATP-005) |
| Grain | What one row of a fact table represents |
| MDM | Master Data Management — matching duplicate records across source systems and resolving them into golden records (EATP-005) |
| Role-playing dimension | One dimension referenced multiple times in different roles |
| SCD | Slowly Changing Dimension |
| Semi-additive | A measure that sums across some dimensions but not time |
| Surrogate key | A warehouse-generated key with no business meaning |
| Survivorship | The rule set deciding which value wins for each attribute of a golden record when matched sources disagree (EATP-005) |
