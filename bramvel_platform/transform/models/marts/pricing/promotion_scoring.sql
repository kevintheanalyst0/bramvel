{{ config(materialized='table') }}

-- Grain: one row per category. Promotional-ROI decomposition combining
-- promotional_lift.sql and pullforward.sql into a net EUR margin impact,
-- flagging `is_underperforming` when it is negative (see
-- projects/EATP-020/src/promotion/scoring.py and README.md's Method
-- section for the full decomposition).

select * from read_parquet('projects/EATP-020/outputs/promotion_scoring.parquet')
