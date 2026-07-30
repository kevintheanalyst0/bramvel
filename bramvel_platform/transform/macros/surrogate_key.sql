{% macro surrogate_key(field_list) -%}
cast(
    (
        md5_number(
            {% for field in field_list %}
            coalesce(cast({{ field }} as varchar), '')
            {%- if not loop.last %} || '||' || {% endif %}
            {% endfor %}
        )
        % 9223372036854775807
    ) as bigint
)
{%- endmacro %}
