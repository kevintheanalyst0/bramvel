{{ config(materialized='table') }}

-- Grain: one row per substitute product pair (top-2-by-revenue products
-- within one dim_product.subcategory_id -- the finest product grouping
-- this warehouse has; see projects/EATP-020/src/promotion/
-- cannibalization.py and README.md's Limitations for why this is a proxy,
-- not a verified substitute mapping). `cross_effect_coef` is product A's
-- promotional-share effect on product B's demand, net of B's own
-- promotional share and seasonality.

select * from read_parquet('projects/EATP-020/outputs/cannibalization_pairs.parquet')
