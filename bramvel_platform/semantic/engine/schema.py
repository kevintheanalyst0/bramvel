"""Physical layout of the `core` schema this engine reads, per
docs/catalogs/conformed-dimensions.md and the actual tables EATP-001 built.

Only the foreign keys the query engine needs to join are listed here — not a
full re-statement of the warehouse model.
"""

from __future__ import annotations

# fact table -> {dimension short name: FK column on the fact}.
# "date" here is always the fact's single, unambiguous date FK. Facts with
# more than one date role (order/promised/receipt, opened/closed, ...) omit
# "date" — those roles are joined explicitly per-metric via `requires_dims`
# in the registry, not through this default map.
FACT_DIMENSIONS: dict[str, dict[str, str]] = {
    "fact_sales_line": {
        "date": "date_key",
        "product": "product_key",
        "customer": "customer_key",
        "store": "store_key",
        "warehouse": "warehouse_key",
        "employee": "employee_key",
        "geography": "geography_key",
        "sales_channel": "sales_channel_key",
        "promotion": "promotion_key",
        "currency": "currency_key",
    },
    "fact_sales_transaction": {
        "date": "date_key",
        "customer": "customer_key",
        "store": "store_key",
        "geography": "geography_key",
        "sales_channel": "sales_channel_key",
        "currency": "currency_key",
    },
    "fact_return_line": {
        "date": "date_key",
        "product": "product_key",
        "customer": "customer_key",
        "geography": "geography_key",
        "sales_channel": "sales_channel_key",
        "currency": "currency_key",
    },
    "fact_inventory_snapshot": {
        "date": "date_key",
        "product": "product_key",
        "supplier": "supplier_key",
        "store": "store_key",
        "warehouse": "warehouse_key",
        "currency": "currency_key",
    },
    "fact_inventory_movement": {
        "date": "date_key",
        "product": "product_key",
        "supplier": "supplier_key",
        "employee": "employee_key",
        "store": "store_key",
        "warehouse": "warehouse_key",
        "currency": "currency_key",
    },
    "fact_purchase_order_line": {
        "date": "order_date_key",  # the period-filter default; promised/receipt roles are joined explicitly via requires_dims
        "product": "product_key",
        "supplier": "supplier_key",
        "warehouse": "warehouse_key",
        "currency": "currency_key",
    },
    "fact_goods_receipt": {
        "date": "date_key",
        "product": "product_key",
        "supplier": "supplier_key",
        "warehouse": "warehouse_key",
        "geography": "geography_key",
        "currency": "currency_key",
    },
    "fact_shipment": {
        "date": "dispatch_date_key",
        "product": "product_key",
        "customer": "customer_key",
        "store": "store_key",
        "warehouse": "warehouse_key",
        "geography": "geography_key",
    },
    "fact_gl_entry": {
        "date": "date_key",
        "supplier": "supplier_key",
        "store": "store_key",
        "warehouse": "warehouse_key",
        "currency": "currency_key",
        "department": "department_key",
    },
    "fact_ap_invoice": {
        "date": "invoice_date_key",
        "supplier": "supplier_key",
        "currency": "currency_key",
    },
    "fact_employee_snapshot": {
        "date": "date_key",
        "employee": "employee_key",
        "department": "department_key",
        "store": "store_key",
        "warehouse": "warehouse_key",
        "geography": "geography_key",
        "currency": "currency_key",
    },
    "fact_service_case": {
        "date": "opened_date_key",
        "product": "product_key",
        "customer": "customer_key",
        "geography": "geography_key",
        "sales_channel": "sales_channel_key",
    },
    "fact_promotion_coverage": {
        "date": "date_key",
        "product": "product_key",
        "store": "store_key",
        "promotion": "promotion_key",
    },
}

# dimension short name -> table name, for resolving GROUP BY attributes like
# "store.country_code" into a join against core.dim_store.
DIMENSION_TABLES: dict[str, str] = {
    "date": "dim_date",
    "product": "dim_product",
    "customer": "dim_customer",
    "store": "dim_store",
    "warehouse": "dim_warehouse",
    "employee": "dim_employee",
    "supplier": "dim_supplier",
    "geography": "dim_geography",
    "sales_channel": "dim_sales_channel",
    "promotion": "dim_promotion",
    "currency": "dim_currency",
    "department": "dim_department",
}


def dim_key_column(dim_short_name: str) -> str:
    """The surrogate key column on a dimension table, e.g. "store" -> store_key."""
    return f"{dim_short_name}_key"
