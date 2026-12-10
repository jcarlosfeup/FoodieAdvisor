{{ config(severity='warn') }}

-- A country with restaurants but no municipality boundaries cannot assign them to cities, so all
-- of its restaurants end up in core.restaurant_excluded as 'no_city'. Run
-- `foodie-collect boundaries --country CC` for each country listed here.
select restaurants.country_code
from {{ ref('stg_osm_country_runs') }} as restaurants
left join {{ ref('stg_osm_country_runs') }} as boundaries
    on boundaries.dataset = 'boundaries'
    and boundaries.country_code = restaurants.country_code
where restaurants.dataset = 'restaurants'
  and boundaries.run_id is null
