select plan_id, credit.amount_usd, credit.min_kwh, credit.max_kwh
from (
    select
        plan_id,
        unnest(from_json(usage_credits, '[{"amount_usd":"DOUBLE","min_kwh":"DOUBLE","max_kwh":"DOUBLE"}]')) as credit
    from {{ ref('stg_efl_terms') }}
)
