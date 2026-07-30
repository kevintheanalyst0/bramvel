-- Grain: one row per country. Source data does not carry region, province,
-- city or postal code — see dim_geography note in schema.yml.

select
    country_code,
    country_name,
    currency_code,
    store_count,
    market_entry_year,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'geography') }}
