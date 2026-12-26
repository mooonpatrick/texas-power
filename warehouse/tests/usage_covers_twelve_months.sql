select count(*) as months
from {{ ref('stg_monthly_usage') }}
having count(*) <> 12
    or count(distinct month(usage_month)) <> 12
    or date_diff('month', min(usage_month), max(usage_month)) <> 11
