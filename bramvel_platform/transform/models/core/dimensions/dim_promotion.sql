-- Grain: one row per promotion. Type 2.
-- Known gap: no source system generates promotion records (mechanic,
-- funding, period) — sales_line only carries an is_promotional flag with no
-- promotion_id to key off. Inventing ~4,800 promotions with fabricated
-- mechanics would violate the "never invent a business figure" rule, so this
-- dimension currently holds only its special members. fact_sales_line uses
-- -1 (Unknown) for promoted lines and -2 (Not Applicable) for the rest.
-- Extending the source generator (EATP-000) to emit real promotions is a
-- prerequisite for populating this dimension for real.

select
    key as promotion_key,
    label as promotion_id,
    cast(null as varchar) as mechanic,
    cast(null as varchar) as funding,
    cast(null as date) as period_start,
    cast(null as date) as period_end,
    cast('{{ var("history_start") }}' as date) as valid_from,
    cast('9999-12-31' as date) as valid_to,
    true as is_current,
    1 as version_number,
    false as is_inferred,
    current_timestamp as loaded_at,
    'system' as source_system
from (select -1 as key, 'Unknown' as label union all select -2, 'Not Applicable')
