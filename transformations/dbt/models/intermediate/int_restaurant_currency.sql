-- A restaurant is current when the latest successful country-wide restaurant run of a country
-- saw it. Restaurants that disappeared from OSM, stopped matching the traditional filter, or were
-- only landed by older per-city box runs are therefore not current (raw keeps them).
select
    restaurants.restaurant_id,
    runs.run_id is not null as is_current,
    runs.country_code
from {{ ref('stg_osm_restaurants') }} as restaurants
left join {{ ref('stg_osm_country_runs') }} as runs
    on runs.dataset = 'restaurants'
    and runs.run_id = restaurants.last_seen_run_id
