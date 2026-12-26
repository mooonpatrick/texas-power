select
    id_key as plan_id,
    status as verification_status,
    cast(terms ->> 'base_charge_usd' as double) as base_charge_usd,
    cast(terms ->> 'delivery_fixed_usd' as double) as delivery_fixed_usd,
    cast(terms ->> 'delivery_cents_per_kwh' as double) as delivery_cents_per_kwh,
    coalesce(cast(terms ->> 'delivery_included_in_energy' as boolean), false) as delivery_included_in_energy,
    cast(terms ->> 'min_usage_fee_usd' as double) as min_usage_fee_usd,
    cast(terms ->> 'min_usage_fee_below_kwh' as double) as min_usage_fee_below_kwh,
    cast(terms ->> 'term_months' as integer) as term_months,
    cast(terms ->> 'termination_fee_usd' as double) as termination_fee_usd,
    cast(terms ->> 'termination_fee_per_month_usd' as double) as termination_fee_per_month_usd,
    cast(terms ->> 'autopay_credit_usd' as double) as autopay_credit_usd,
    cast(terms ->> 'signup_fee_usd' as double) as signup_fee_usd,
    terms -> 'energy_tiers' as energy_tiers,
    terms -> 'usage_credits' as usage_credits
from {{ source('raw', 'efl_terms') }}
where method in ('{{ var("extraction_method") }}', 'current')
{% if var('verified_only') %}
    and (status = 'ok' or method = 'current')
{% endif %}
