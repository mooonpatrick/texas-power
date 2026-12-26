select plan_id, tier.from_kwh, tier.to_kwh, tier.cents_per_kwh
from (
    select
        plan_id,
        unnest(from_json(energy_tiers, '[{"from_kwh":"DOUBLE","to_kwh":"DOUBLE","cents_per_kwh":"DOUBLE"}]')) as tier
    from {{ ref('stg_efl_terms') }}
)
