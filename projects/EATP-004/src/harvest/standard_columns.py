"""Fallback descriptions for the boilerplate columns every conformed table
carries, per docs/catalogs/conformed-dimensions.md's "Standard columns"
section and its `fact_sales_line` reference definition. EATP-001's own
`schema.yml` files document each model's business-specific columns but
don't repeat these universal ones per model -- this module is the single
place that generic meaning is spelled out, so the catalog doesn't show a
blank description for a column whose meaning is actually on record.

This is NOT a substitute for real per-column documentation: a business
column EATP-001 never described (e.g. `dim_customer.email`,
`fact_gl_entry.account_code`) stays undocumented here -- inventing its
meaning would violate the project's "never invent a business figure" rule in
spirit. `run.py` only falls back to this module when dbt's own manifest has
no description at all for a column.
"""

from __future__ import annotations

# Base measure name (currency suffix stripped) -> meaning, straight from
# docs/catalogs/conformed-dimensions.md's `fact_sales_line` reference
# definition ("the most used table. Others follow the same pattern") and its
# identity: net_sales_amount = gross_sales_amount - discount_amount. Applies
# wherever those exact base names recur (fact_sales_line, fact_sales_transaction)
# -- not extrapolated to a different fact's differently-named amount columns.
_BASE_MEASURES: dict[str, str] = {
    "gross_sales_amount": "Gross sales amount before discount. Additive.",
    "discount_amount": "Discount amount. Additive.",
    "net_sales_amount": "Net sales amount: gross_sales_amount - discount_amount. Additive.",
    "tax_amount": "Tax amount. Additive.",
    "cost_amount": "Cost amount. Additive.",
}
_CURRENCY_SUFFIXES: dict[str, str] = {
    "_local": " In local (transaction) currency.",
    "_eur": " Converted to EUR.",
}

EXACT: dict[str, str] = {
    "sold_quantity": "Quantity sold. Additive.",
    "valid_from": "Type 2 effective start date.",
    "valid_to": "Type 2 effective end date; 9999-12-31 when current.",
    "is_current": "True for the current version of each natural key.",
    "version_number": "Type 2 version number, starting at 1.",
    "is_inferred": "True when this row was created by a late-arriving fact, not by a real source record.",
    "loaded_at": "Timestamp this row was loaded by the pipeline.",
    "source_system": "Source system this row was loaded from.",
    "batch_id": "ETL batch identifier for this load.",
    # docs/catalogs/conformed-dimensions.md's fact_sales_line reference definition
    # names these two explicitly as "degenerate dimension"; every other fact's
    # own business-document number column (po_number, invoice_number, ...)
    # follows the identical pattern and is covered by the *_number rule below.
    "transaction_number": "Degenerate dimension: natural transaction identifier from the source system.",
    "line_number": "Degenerate dimension: natural line identifier from the source system.",
}


def _own_primary_key_column(table: str) -> str:
    """`fact_sales_line` -> `sales_line_key`, `dim_product` -> `product_key` --
    the naming convention docs/catalogs/conformed-dimensions.md's "Standard
    columns" section and the `fact_sales_line` reference definition both use
    throughout: a table's own surrogate key drops its `dim_`/`fact_` prefix.
    """
    for prefix in ("dim_", "fact_"):
        if table.startswith(prefix):
            return table[len(prefix) :] + "_key"
    return table + "_key"


def standard_description(table: str, column: str) -> str | None:
    """A generic, source-grounded description for a boilerplate column, or
    None if `column` isn't one of the recognised standard patterns -- the
    caller keeps it undocumented rather than guessing.
    """
    if column in EXACT:
        return EXACT[column]

    for suffix, currency_note in _CURRENCY_SUFFIXES.items():
        if column.endswith(suffix):
            base = column[: -len(suffix)]
            if base in _BASE_MEASURES:
                return _BASE_MEASURES[base] + currency_note

    if column.endswith("_key"):
        if column == _own_primary_key_column(table):
            return "Surrogate key."
        dimension = column[: -len("_key")]
        return f"Foreign key to dim_{dimension}. -1 (Unknown) or -2 (Not applicable) for special members."

    if column.endswith("_id"):
        return "Natural key from the source system."

    if column.endswith("_number") and table.startswith("fact_"):
        return "Degenerate dimension: natural business document/line number from the source system."

    return None
