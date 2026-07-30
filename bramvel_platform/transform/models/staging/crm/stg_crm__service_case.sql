-- Grain: one row per customer service case.

select
    case_id,
    customer_id,
    related_transaction_id,
    case_type,
    channel,
    opened_at,
    closed_at,
    status,
    reopen_count,
    handling_employee_id,
    satisfaction_score,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'service_case') }}
