-- Passthrough of EATP-005's computed supplier match output
-- (projects/EATP-005/src/matching/supplier_matching.py). Expected empty at
-- the generator's current behaviour -- no duplicate-supplier defect is
-- injected (bramvel_platform/source_systems/README.md), so supplier
-- deduplication is evaluated empirically, never against a ground truth
-- file. Same shape and role as mdm_customer_crosswalk.

select
    source_supplier_id,
    golden_supplier_id,
    is_canonical,
    match_method,
    matched_on,
    match_confidence
from {{ source('mdm', 'supplier_crosswalk') }}
