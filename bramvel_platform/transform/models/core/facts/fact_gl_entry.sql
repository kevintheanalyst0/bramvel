{{
    config(
        materialized='incremental',
        unique_key='gl_entry_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per journal line. Already carries both local and EUR
-- amounts — no conversion needed. store_id/warehouse_id/supplier_id are
-- optional in the source (a corporate overhead entry has none of them):
-- null means -2 (Not Applicable), present-but-unresolvable means -1.

with entries as (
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
        _source_system,
        _batch_id
    from {{ ref('stg_erp__gl_entry') }}
    {% if is_incremental() %}
    where cast(strftime(entry_date, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
)

select
    {{ surrogate_key(['entry_id']) }} as gl_entry_key,
    cast(strftime(e.entry_date, '%Y%m%d') as integer) as date_key,
    case when e.supplier_id is null then -2 else coalesce(dsup.supplier_key, -1) end
        as supplier_key,
    case when e.store_id is null then -2 else coalesce(dst.store_key, -1) end as store_key,
    case when e.warehouse_id is null then -2 else coalesce(dwh.warehouse_key, -1) end
        as warehouse_key,
    coalesce(dcur.currency_key, -1) as currency_key,
    case when e.department_id is null then -2 else coalesce(ddep.department_key, -1) end
        as department_key,
    e.entry_id as entry_number,
    e.journal_id,
    e.account_code,
    e.account_name,
    e.account_type,
    round(e.debit_amount_local, 2) as debit_amount_local,
    round(e.credit_amount_local, 2) as credit_amount_local,
    round(e.debit_amount_eur, 2) as debit_amount_eur,
    round(e.credit_amount_eur, 2) as credit_amount_eur,
    current_timestamp as loaded_at,
    e._source_system as source_system,
    e._batch_id as batch_id
from entries as e
left join {{ ref('dim_supplier') }} as dsup
    on e.supplier_id = dsup.supplier_id
    and e.entry_date between dsup.valid_from and dsup.valid_to
left join {{ ref('dim_store') }} as dst
    on e.store_id = dst.store_id
    and e.entry_date between dst.valid_from and dst.valid_to
left join {{ ref('dim_warehouse') }} as dwh
    on e.warehouse_id = dwh.warehouse_id
    and e.entry_date between dwh.valid_from and dwh.valid_to
left join {{ ref('dim_currency') }} as dcur
    on e.currency_code = dcur.currency_code
left join {{ ref('dim_department') }} as ddep
    on e.department_id = ddep.department_id
    and e.entry_date between ddep.valid_from and ddep.valid_to
