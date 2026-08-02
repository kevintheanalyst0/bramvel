{{ config(materialized='table') }}

-- Grain: one row per case type, sales channel, calendar month (opened date).
-- Feeds the Customer Service tab. Pre-aggregates what
-- first_contact_resolution_pct, average_resolution_time and cases_per_1000_
-- transactions already compute in bramvel_platform/semantic/registry/
-- customer_service.yaml, so the dashboard's case-type/channel breakdowns
-- (not a shape the resolver's single grouped-aggregate query produces
-- cleanly alongside the hours-based average) don't re-scan fact_service_case
-- per request.
--
-- resolution_hours_sum/closed_count let the app recompute the average
-- (SUM/COUNT) at whatever grouping it needs, since AVG is not additive
-- across this table's rows.

select
    f.case_type,
    f.sales_channel_key,
    od.year,
    od.month,
    count(*) as case_count,
    count(*) filter (where f.status = 'CLOSED') as closed_count,
    count(*) filter (where f.status = 'CLOSED' and f.reopen_count = 0) as fcr_count,
    count(*) filter (where f.reopen_count > 0) as reopened_count,
    sum(
        date_diff('day', od.calendar_date, cd.calendar_date) * 24
    ) filter (where f.status = 'CLOSED') as resolution_hours_sum,
    count(*) filter (where f.satisfaction_score is not null) as satisfaction_rated_count,
    sum(f.satisfaction_score) as satisfaction_score_sum,
    current_timestamp as loaded_at
from {{ ref('fact_service_case') }} as f
inner join {{ ref('dim_date') }} as od on f.opened_date_key = od.date_key
left join {{ ref('dim_date') }} as cd on f.closed_date_key = cd.date_key
group by f.case_type, f.sales_channel_key, od.year, od.month
