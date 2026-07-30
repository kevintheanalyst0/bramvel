-- Grain: one row per SKU, per monthly extract. The source publishes a full
-- monthly snapshot of the product master, not a change log — dim_product
-- reconstructs Type 2 history in core by diffing consecutive months.

select
    product_id,
    product_name,
    category,
    subcategory_id,
    brand_name,
    is_private_label,
    pos_category,
    base_price_eur,
    description,
    {{ extract_month('_batch_id') }} as extract_month,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'product') }}
