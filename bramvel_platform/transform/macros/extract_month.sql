{% macro extract_month(batch_id_column) -%}
make_date(
    cast(split_part({{ batch_id_column }}, '-', 3) as integer) // 100,
    cast(split_part({{ batch_id_column }}, '-', 3) as integer) % 100,
    1
)
{%- endmacro %}
