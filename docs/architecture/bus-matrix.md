# Enterprise Bus Matrix

Which business processes share which conformed dimensions. This is the integration
blueprint: any two processes sharing a dimension can be analysed together.

Dimension definitions: `docs/catalogs/conformed-dimensions.md`.

---

## Matrix

| Business process | Fact table | date | product | customer | supplier | employee | store | warehouse | geography | channel | promotion | currency | department |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Retail sales | `fact_sales_line` | ● | ● | ● | | ● | ● | | ● | ● | ● | ● | |
| E-commerce sales | `fact_sales_line` | ● | ● | ● | | | | ● | ● | ● | ● | ● | |
| Returns | `fact_return_line` | ● | ● | ● | | ● | ● | | ● | ● | | ● | |
| Inventory position | `fact_inventory_snapshot` | ● | ● | | ● | | ● | ● | ● | | | ● | |
| Inventory movement | `fact_inventory_movement` | ● | ● | | ● | ● | ● | ● | ● | | | ● | |
| Procurement | `fact_purchase_order_line` | ● | ● | | ● | ● | | ● | ● | | | ● | |
| Goods receipt | `fact_goods_receipt` | ● | ● | | ● | ● | | ● | ● | | | ● | |
| Logistics | `fact_shipment` | ● | ● | ● | ● | | ● | ● | ● | ● | | ● | |
| General ledger | `fact_gl_entry` | ● | | | ● | | ● | ● | ● | | | ● | ● |
| Accounts payable | `fact_ap_invoice` | ● | | | ● | | | | ● | | | ● | ● |
| Workforce | `fact_employee_snapshot` | ● | | | | ● | ● | ● | ● | | | ● | ● |
| Customer service | `fact_service_case` | ● | ● | ● | | ● | ● | | ● | ● | | | |

## Reading the matrix

- A dot means the fact table has a foreign key to that dimension.
- Two processes sharing a dimension can be compared along it. Retail sales and
  inventory position share `product`, `store`, `date` — so sell-through analysis works.
- A missing dot is a deliberate statement, not an omission. E-commerce sales have no
  `store` because they ship from a warehouse; click-and-collect is modelled as a
  channel attribute plus a fulfilment store on the transaction header.

## Adding a process

1. Reuse existing conformed dimensions. Do not create variants.
2. If a genuinely new dimension is required, write an ADR first.
3. Add the row here, add the definition to the catalog, update `docs/INDEX.md`.
