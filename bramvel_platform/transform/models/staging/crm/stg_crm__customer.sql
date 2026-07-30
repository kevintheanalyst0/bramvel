-- Grain: one row per customer, per monthly extract. Monthly snapshot of the
-- customer master; dim_customer reconstructs Type 2 history in core.
-- source_system here is a business attribute (registration path: crm vs
-- ecommerce) — deliberately distinct from the _source_system audit column.
-- Duplicate CRM/e-commerce registrations for the same physical person are a
-- documented defect resolved by EATP-005 (MDM), not here.

select
    customer_id,
    customer_name,
    email,
    phone,
    address,
    country_code,
    registration_channel,
    registration_date,
    loyalty_tier,
    marketing_consent,
    is_active,
    source_system as registration_source_system,
    {{ extract_month('_batch_id') }} as extract_month,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'customer') }}
