-- Grain: one row per supplier. Single extract — source does not provide
-- payment_terms or lead_time (aspirational attributes in the catalog note);
-- dim_supplier carries only the attributes the source actually has.

select
    supplier_id,
    supplier_name,
    country,
    address,
    otif_rate,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'supplier') }}
