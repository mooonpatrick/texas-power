select p.plan_id
from {{ ref('dim_plan') }} as p
left join {{ ref('fct_monthly_cost') }} as f using (plan_id)
group by p.plan_id
having count(f.usage_month) <> 12 or count(distinct f.usage_month) <> 12
