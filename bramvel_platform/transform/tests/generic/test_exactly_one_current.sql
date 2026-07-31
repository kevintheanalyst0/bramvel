{% test exactly_one_current(model, natural_key_column, is_current_column='is_current') %}

-- docs/engineering/data-quality.md, "Mandatory tests": every Type 2 dimension
-- must have exactly one row with is_current = true per natural key — not just
-- "at most one" (dbt_utils.unique_combination_of_columns where is_current
-- already covers that half). This catches the other failure mode: a natural
-- key with zero current rows (e.g. a broken history rebuild that leaves every
-- version closed).

select {{ natural_key_column }}
from {{ model }}
group by {{ natural_key_column }}
having sum(case when {{ is_current_column }} then 1 else 0 end) <> 1

{% endtest %}
