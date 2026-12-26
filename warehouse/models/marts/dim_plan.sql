select
    t.plan_id,
    t.plan_id = 'current' as is_current,
    o.company,
    o.product,
    o.tdu,
    o.advertised_cents_1000,
    t.term_months,
    t.base_charge_usd,
    t.delivery_fixed_usd as label_delivery_fixed_usd,
    t.delivery_cents_per_kwh as label_delivery_cents_per_kwh,
    t.delivery_included_in_energy,
    t.min_usage_fee_usd,
    t.min_usage_fee_below_kwh,
    t.termination_fee_usd,
    t.termination_fee_per_month_usd,
    t.autopay_credit_usd,
    t.signup_fee_usd,
    -- After a shorter contract ends, the price for the rest of the year is unknown
    coalesce(t.term_months >= 12, false) as is_full_year,
    t.verification_status
from {{ ref('stg_efl_terms') }} as t
inner join {{ ref('stg_offers') }} as o using (plan_id)
