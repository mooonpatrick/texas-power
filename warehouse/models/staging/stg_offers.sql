select
    id_key as plan_id,
    trim(company) as company,
    trim(product) as product,
    trim(tdu) as tdu,
    rate_type,
    collected_on
from {{ source('raw', 'offers') }}
