-- Grain: one row per department. Single extract, same bootstrap note as
-- store and warehouse.

select
    department_id,
    department_group,
    department_name,
    country_code,
    store_format,
    warehouse_id,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'department') }}
