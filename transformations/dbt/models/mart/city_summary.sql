{{ config(
    indexes=[{'columns': ['country_code']}],
    post_hook="create index if not exists {{ this.name }}_search_trgm on {{ this }} using gin (search_text gin_trgm_ops)",
) }}

-- Cities offered in the city search and autocomplete:
--   * every city with restaurants;
--   * in collected countries (a country-wide restaurant run exists): the main city of every
--     municipality, also when it has no traditional restaurants (is_collected, restaurant_count 0);
--   * in supported countries not collected yet: every GeoNames place except neighbourhoods and
--     historical/abandoned places (is_collected false, restaurant_count 0, no extent).
-- The extent columns let the map fit all restaurants of a city.
with restaurant_stats as (
    select
        city_id,
        count(*) as restaurant_count,
        min(latitude) as min_latitude,
        max(latitude) as max_latitude,
        min(longitude) as min_longitude,
        max(longitude) as max_longitude
    from {{ ref('restaurant') }}
    group by city_id
),

collected_countries as (
    select distinct country_code
    from {{ ref('stg_osm_country_runs') }}
    where dataset = 'restaurants'
),

municipality_cities as (
    select distinct main_city_id as city_id
    from {{ ref('municipality') }}
    where main_city_id is not null
),

candidates as (
    select
        city.*,
        collected_countries.country_code is not null as is_collected,
        municipality_cities.city_id is not null as is_municipality_city
    from {{ ref('city') }} as city
    left join collected_countries using (country_code)
    left join municipality_cities using (city_id)
)

select
    city.city_id,
    city.name,
    city.asciiname,
    city.country_code,
    country.country_name,
    city.name || ', ' || coalesce(country.country_name, city.country_code) as label,
    -- Name, ASCII name and GeoNames alternate names (e.g. "Lisboa", "Oporto") for autocomplete.
    lower(concat_ws(',', city.name, city.asciiname, city.alternatenames)) as search_text,
    city.population,
    city.latitude,
    city.longitude,
    city.is_collected,
    coalesce(stats.restaurant_count, 0) as restaurant_count,
    -- Restaurants in the whole country: ranks cities of countries already covered first.
    coalesce(sum(stats.restaurant_count) over (partition by city.country_code), 0) as country_restaurant_count,
    stats.min_latitude,
    stats.max_latitude,
    stats.min_longitude,
    stats.max_longitude
from candidates as city
left join restaurant_stats as stats using (city_id)
left join {{ ref('country') }} as country using (country_code)
where stats.city_id is not null
    or (city.is_collected and city.is_municipality_city)
    or (
        not city.is_collected
        and city.country_code in ('{{ var("traditional_country_codes") | join("', '") }}')
        and coalesce(city.feature_code, '') not in ('{{ var("non_city_feature_codes") | join("', '") }}')
    )
