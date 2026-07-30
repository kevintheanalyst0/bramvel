-- Grain: one row per journal line. Already carries both local and EUR
-- amounts — no conversion needed downstream.

select
    entry_id,
    journal_id,
    entry_date,
    account_code,
    account_name,
    account_type,
    department_id,
    store_id,
    warehouse_id,
    supplier_id,
    currency_code,
    debit_amount_local,
    credit_amount_local,
    debit_amount_eur,
    credit_amount_eur,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'gl_entry') }}
