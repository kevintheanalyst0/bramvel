-- Grain: one row per employee, per monthly extract. Monthly snapshot;
-- dim_employee reconstructs Type 2 history (department, position,
-- employment_type) in core. base_salary_eur feeds fact_employee_snapshot,
-- not the dimension, to avoid spurious versioning on every pay change.

select
    employee_id,
    employee_name,
    department_id,
    position,
    employment_type,
    base_salary_eur,
    {{ extract_month('_batch_id') }} as extract_month,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'employee') }}
