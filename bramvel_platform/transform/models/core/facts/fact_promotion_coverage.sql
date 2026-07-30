{{ config(materialized='table') }}

-- Grain: one row per SKU, one store, one promotion, one day. Factless.
--
-- Known gap: same root cause as dim_promotion — no source system generates
-- a promotion calendar (which SKUs were promoted, in which stores, on which
-- days), only sales_line.is_promotional at the moment of sale. Coverage
-- (promoted-but-not-sold instances) cannot be derived from a sales fact, so
-- this table builds with the declared grain and zero rows rather than
-- inventing a promotion calendar. Populating it for real is a prerequisite
-- for EATP-000 to add: a promotion entity with mechanic/funding/period and
-- its per-store-per-SKU-per-day coverage.

select
    cast(null as bigint) as promotion_coverage_key,
    cast(null as integer) as date_key,
    cast(null as bigint) as product_key,
    cast(null as bigint) as store_key,
    cast(null as bigint) as promotion_key
where false
