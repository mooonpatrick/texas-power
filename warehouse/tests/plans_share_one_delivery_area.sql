select count(distinct tdu) as areas
from {{ ref('dim_plan') }}
having count(distinct tdu) > 1
