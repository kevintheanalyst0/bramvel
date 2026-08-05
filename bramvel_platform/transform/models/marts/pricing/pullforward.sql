{{ config(materialized='table') }}

-- Grain: one row per category. Tests whether a week's promotional
-- intensity predicts a demand shortfall in the following
-- `post_window_weeks` weeks, net of seasonality (see
-- projects/EATP-020/src/promotion/pullforward.py). `net_lift_coef` =
-- `gross_lift_coef` + `post_promo_coef` is the promotional lift net of
-- pull-forward the charter's acceptance criteria ask for.

select * from read_parquet('projects/EATP-020/outputs/pullforward.parquet')
