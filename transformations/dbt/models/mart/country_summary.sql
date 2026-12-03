-- Countries with at least one restaurant, counting only cities that have restaurants.
select
    country_code,
    max(country_name) as country_name,
    count(*) as city_count,
    sum(restaurant_count) as restaurant_count
from {{ ref('city_summary') }}
where restaurant_count > 0
group by country_code
