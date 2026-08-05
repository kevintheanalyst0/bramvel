{{ config(materialized='table') }}

-- Grain: one row per current, identified customer (dim_customer.is_current,
-- customer_key > 0). EATP-018 Customer Segmentation.
--
-- Like its Advanced Analytics siblings' own marts (EATP-016's forecast_
-- sales_weekly_by_store_category.sql, EATP-017's demand_sku_location_
-- week.sql), this is not a SQL aggregation of `core` -- it is the output
-- of a Python pipeline (projects/EATP-018/src/run_pipeline.py: RFM
-- quintile scoring + KMeans behavioural clustering, k selected by
-- silhouette score), read via read_parquet rather than re-implemented in
-- SQL, which dbt has no facility to fit a clustering model in.
--
-- customer_key is re-resolved here against the *current* dim_customer at
-- mart-build time, not trusted from the parquet's own snapshot -- same
-- precedent as EATP-017's product_key re-resolution (its own header
-- comment): the dimension can change between a pipeline run and a later
-- `dbt build`.
--
-- rfm_segment is the interpretable baseline (src/rfm/segment.py);
-- cluster_segment_id/cluster_segment_name is the primary, behavioural
-- segmentation (src/clustering/) the charter's acceptance criteria are
-- written against. Both are carried so a consumer can compare them
-- directly, per the charter's own scope: "RFM baseline is reported
-- alongside the clustering result."
--
-- Path is repo-root-relative: every documented `dbt build` invocation in
-- this repository runs from the repo root.

with segments as (
    select * from read_parquet('projects/EATP-018/outputs/segment_assignment.parquet')
),

current_customer as (
    select customer_key, customer_id
    from {{ ref('dim_customer') }}
    where is_current and customer_key > 0
)

select
    cc.customer_key,
    s.customer_id,
    s.rfm_segment,
    s.cluster_segment_id,
    s.cluster_segment_name,
    cast(s.as_of_date as date) as as_of_date,
    s.generated_at
from segments as s
inner join current_customer as cc on s.customer_id = cc.customer_id
