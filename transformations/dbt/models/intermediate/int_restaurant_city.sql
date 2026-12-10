-- Assign each current restaurant to a city:
--   1. the main city of the municipality that contains it (municipalities of the country whose
--      run saw it), so riverside Gaia restaurants stay in Gaia although Porto's centre is closer;
--   2. otherwise (outside every municipality polygon, e.g. on a pier, or in a municipality with
--      no GeoNames place) the nearest municipality main city of the same country.
-- Cities are never split into GeoNames neighbourhoods, because only main cities are candidates.
with restaurants as (
    select
        restaurants.restaurant_id,
        currency.country_code,
        st_setsrid(st_makepoint(restaurants.longitude, restaurants.latitude), 4326) as point
    from {{ ref('stg_osm_restaurants') }} as restaurants
    join {{ ref('int_restaurant_currency') }} as currency using (restaurant_id)
    where currency.is_current
),

in_municipality as (
    select distinct on (restaurants.restaurant_id)
        restaurants.restaurant_id,
        municipality.municipality_id,
        municipality.main_city_id
    from restaurants
    join {{ ref('municipality') }} as municipality
        on municipality.country_code = restaurants.country_code
        and st_covers(municipality.geom, restaurants.point)
    order by restaurants.restaurant_id, municipality.main_city_id is null, municipality.municipality_id
),

main_cities as (
    select distinct city.city_id, city.country_code, city.latitude, city.longitude
    from {{ ref('municipality') }} as municipality
    join {{ ref('city') }} as city on city.city_id = municipality.main_city_id
),

assigned as (
    select
        restaurants.restaurant_id,
        restaurants.point,
        in_municipality.municipality_id,
        coalesce(in_municipality.main_city_id, nearest.city_id) as city_id,
        case when in_municipality.main_city_id is not null then 'municipality' else 'nearest_city' end
            as city_assignment
    from restaurants
    left join in_municipality using (restaurant_id)
    left join lateral (
        select main_cities.city_id
        from main_cities
        where in_municipality.main_city_id is null
          and main_cities.country_code = restaurants.country_code
        order by
            st_distance(
                restaurants.point::geography,
                st_setsrid(st_makepoint(main_cities.longitude, main_cities.latitude), 4326)::geography
            ),
            main_cities.city_id
        limit 1
    ) as nearest on true
)

select
    assigned.restaurant_id,
    assigned.city_id,
    assigned.municipality_id,
    assigned.city_assignment,
    st_distance(
        assigned.point::geography,
        st_setsrid(st_makepoint(city.longitude, city.latitude), 4326)::geography
    ) as distance_to_city_centre_m
from assigned
join {{ ref('city') }} as city using (city_id)
