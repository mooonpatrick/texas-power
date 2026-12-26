with plan_month as (
    select p.*, u.usage_month, u.kwh, u.is_estimated
    from {{ ref('dim_plan') }} as p
    cross join {{ ref('stg_monthly_usage') }} as u
),

energy as (
    select
        pm.plan_id,
        pm.usage_month,
        sum(greatest(0, least(pm.kwh, coalesce(t.to_kwh, pm.kwh)) - t.from_kwh)) as covered_kwh,
        sum(greatest(0, least(pm.kwh, coalesce(t.to_kwh, pm.kwh)) - t.from_kwh) * t.cents_per_kwh) / 100 as energy_usd
    from plan_month as pm
    inner join {{ ref('plan_energy_tier') }} as t using (plan_id)
    group by all
),

credits as (
    select
        pm.plan_id,
        pm.usage_month,
        coalesce(sum(c.amount_usd) filter (
            where pm.kwh >= c.min_kwh and pm.kwh <= coalesce(c.max_kwh, pm.kwh)
        ), 0) as credit_usd,
        bool_or(
            abs(pm.kwh - c.min_kwh) <= {{ var('near_threshold') }} * c.min_kwh
            or coalesce(abs(pm.kwh - c.max_kwh) <= {{ var('near_threshold') }} * c.max_kwh, false)
        ) as is_near_credit_threshold
    from plan_month as pm
    inner join {{ ref('plan_usage_credit') }} as c using (plan_id)
    group by all
),

components as (
    select
        pm.plan_id,
        pm.usage_month,
        pm.kwh,
        pm.is_estimated,
        -- Tiers with a gap or overlap give no price rather than a wrong one
        case when abs(e.covered_kwh - pm.kwh) < 1e-6 then e.energy_usd end as energy_usd,
        coalesce(pm.base_charge_usd, 0) as base_usd,
        case when pm.delivery_included_in_energy then 0
            else {{ var('delivery_fixed_usd') }} end as delivery_fixed_usd,
        case when pm.delivery_included_in_energy then 0
            else pm.kwh / 100 * {{ var('delivery_cents_per_kwh') }} end as delivery_usage_usd,
        case
            when coalesce(pm.min_usage_fee_usd, 0) = 0 then 0
            when pm.min_usage_fee_below_kwh is null then null
            when pm.kwh < pm.min_usage_fee_below_kwh then pm.min_usage_fee_usd
            else 0
        end as min_usage_fee_usd,
        coalesce(c.credit_usd, 0) as credit_usd,
        coalesce(pm.autopay_credit_usd, 0) as autopay_credit_usd,
        coalesce(c.is_near_credit_threshold, false) as is_near_credit_threshold
    from plan_month as pm
    left join energy as e using (plan_id, usage_month)
    left join credits as c using (plan_id, usage_month)
)

select
    *,
    energy_usd + base_usd + delivery_fixed_usd + delivery_usage_usd + min_usage_fee_usd
        - credit_usd - autopay_credit_usd as total_usd
from components
