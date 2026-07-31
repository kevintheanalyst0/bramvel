-- Passthrough of the conservative marketing_consent survivorship rule
-- (projects/EATP-005/src/survivorship/customer_survivorship.py): consent
-- survives only if every merged registration gave it. One row per merged
-- cluster only -- customers with no match keep their own raw consent value
-- unchanged (dim_customer.sql coalesces against this table).

select
    golden_customer_id,
    marketing_consent,
    cluster_size
from {{ source('mdm', 'customer_golden_attribute') }}
