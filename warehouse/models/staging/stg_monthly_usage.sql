select
    cast(month || '-01' as date) as usage_month,
    kwh,
    note is not null as is_estimated
from {{ source('raw', 'monthly_usage') }}
