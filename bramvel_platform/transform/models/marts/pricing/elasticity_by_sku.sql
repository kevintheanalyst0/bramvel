{{ config(materialized='table') }}

-- Grain: one row per key SKU (top-3-by-revenue per category with enough
-- history and own price variation -- see projects/EATP-020/README.md).
-- Same read_parquet pattern as elasticity_by_category.sql.

select * from read_parquet('projects/EATP-020/outputs/elasticity_by_sku.parquet')
