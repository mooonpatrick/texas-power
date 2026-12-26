select
    cast(month || '-01' as date) as usage_month,
    kwh
from {{ source('raw', 'monthly_usage') }}
