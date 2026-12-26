select
    id_key as plan_id,
    trim(company) as company,
    trim(product) as product,
    trim(tdu) as tdu,
    rate_type,
    round(cast(listed_usd_1000 as double) * 100, 2) as advertised_cents_1000,
    collected_on
from {{ source('raw', 'offers') }}
