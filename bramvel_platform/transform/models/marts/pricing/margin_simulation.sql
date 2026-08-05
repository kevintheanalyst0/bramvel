{{ config(materialized='table') }}

-- Grain: one row per category per simulated price-change step (only
-- categories with a negative beta_price get simulated -- see
-- projects/EATP-020/src/elasticity/simulate.py). `is_optimal` marks the
-- margin-maximising step within the simulated +/-20% range for that
-- category; `README.md`'s "margin opportunity" figures come from those
-- rows.

select * from read_parquet('projects/EATP-020/outputs/margin_simulation.parquet')
