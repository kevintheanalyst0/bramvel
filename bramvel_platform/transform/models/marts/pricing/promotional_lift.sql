{{ config(materialized='table') }}

-- Grain: one row per category. Line-level mean-quantity comparison
-- between promotional and non-promotional sales lines (see
-- projects/EATP-020/src/promotion/lift.py) -- `estimated_uplift_ratio`
-- is checked against the generator's own documented
-- `_PROMO_UPLIFT_BY_CATEGORY` constant (`documented_uplift_ratio`) as a
-- calibration sanity check.

select * from read_parquet('projects/EATP-020/outputs/promotional_lift.parquet')
