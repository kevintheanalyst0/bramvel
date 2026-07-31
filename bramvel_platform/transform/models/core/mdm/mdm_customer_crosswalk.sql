-- Passthrough of EATP-005's computed customer match output
-- (projects/EATP-005/src/matching/customer_matching.py). One row per
-- customer_id touched by a match -- both the golden (canonical) member and
-- every duplicate merged into it -- so this table doubles as the audit
-- record the charter requires ("No customer is merged without an audit
-- record"). A customer_id absent from this table was never matched to
-- anything and keeps its own customer_key in dim_customer.

select
    source_customer_id,
    golden_customer_id,
    is_canonical,
    match_method,
    matched_on,
    match_confidence
from {{ source('mdm', 'customer_crosswalk') }}
