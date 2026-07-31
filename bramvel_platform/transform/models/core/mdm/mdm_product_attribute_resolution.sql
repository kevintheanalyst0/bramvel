-- Product category conflict detection + resolution, computed directly in
-- SQL. Unlike customer/supplier this is not a record-linkage problem --
-- there is exactly one row per product_id, never a duplicate to link -- so
-- no Python matching step is needed. The rule is documented and unit
-- tested in projects/EATP-005/src/survivorship/product_survivorship.py;
-- this model applies the identical rule to every current SKU: ERP always
-- wins over POS. docs/business/parameters.md's category/subcategory
-- hierarchy is an ERP concept, and dim_product.category already carries
-- the ERP value -- pos_category is kept here purely for audit.

with monthly as (
    select product_id, category, pos_category, extract_month
    from {{ ref('stg_erp__product') }}
),

latest_month as (
    select max(extract_month) as extract_month from monthly
),

latest as (
    -- Restricted to the current assortment: a delisted SKU's last
    -- appearance is earlier than the global latest month, so it drops out
    -- here rather than surfacing a stale conflict.
    select monthly.product_id, monthly.category as erp_category, monthly.pos_category
    from monthly
    inner join latest_month on monthly.extract_month = latest_month.extract_month
)

select
    product_id,
    erp_category,
    pos_category,
    erp_category as resolved_category,
    'erp' as winning_source,
    erp_category != pos_category as has_conflict
from latest
