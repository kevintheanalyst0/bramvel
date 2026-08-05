{{ config(materialized='table') }}

-- Grain: one row per category. EATP-020 Pricing Optimization. Like
-- EATP-016/017's own forecast marts, this is not a SQL aggregation of
-- `core` -- it is the output of a Python regression pipeline
-- (projects/EATP-020/src/elasticity/), read via read_parquet since dbt
-- has no facility to fit an OLS model. docs/architecture/platform.md's
-- "Consumers read core and mart_* only" still holds: the dashboard reads
-- this table, never the parquet file directly.
--
-- Path is repo-root-relative, per every other Python-output mart's own
-- documented `dbt build` invocation (run from the repo root).

select * from read_parquet('projects/EATP-020/outputs/elasticity_by_category.parquet')
