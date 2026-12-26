with yearly as (
    select
        plan_id,
        sum(kwh) as annual_kwh,
        -- One month without a price leaves the whole year unpriced
        case when count(total_usd) = count(*) then sum(total_usd) end as annual_cost,
        count(*) filter (where credit_usd > 0) as credit_months,
        count(*) filter (where is_near_credit_threshold) as near_credit_threshold_months,
        count(*) filter (where is_estimated) as estimated_months
    from {{ ref('fct_monthly_cost') }}
    group by plan_id
),

current_plan as (
    select y.annual_cost
    from yearly as y
    inner join {{ ref('dim_plan') }} as p using (plan_id)
    where p.is_current
)

select
    case when y.annual_cost is not null then rank() over (order by y.annual_cost nulls last) end as cost_rank,
    p.plan_id,
    p.is_current,
    p.company,
    p.product,
    p.term_months,
    p.verification_status,
    round(y.annual_cost, 2) as annual_cost_usd,
    round(y.annual_cost / nullif(y.annual_kwh, 0) * 100, 2) as avg_cents_per_kwh,
    round(c.annual_cost - y.annual_cost, 2) as savings_vs_current_usd,
    y.credit_months,
    y.near_credit_threshold_months,
    y.estimated_months
from yearly as y
inner join {{ ref('dim_plan') }} as p using (plan_id)
left join current_plan as c on true
