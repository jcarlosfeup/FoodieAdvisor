{{ config(
    indexes=[{'columns': ['country_code']}],
    post_hook="create index if not exists {{ this.name }}_search_trgm on {{ this }} using gin (search_text gin_trgm_ops)",
) }}

-- Cities offered in the city search and autocomplete:
--   * every city with restaurants
--   * the not-yet-collected cities of countries with a traditional-restaurant rule
--     (restaurant_count = 0, no extent)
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
    coalesce(stats.restaurant_count, 0) as restaurant_count,
    -- Restaurants in the whole country: ranks cities of countries already covered first.
    coalesce(sum(stats.restaurant_count) over (partition by city.country_code), 0) as country_restaurant_count,
    stats.min_latitude,
    stats.max_latitude,
    stats.min_longitude,
    stats.max_longitude
from {{ ref('city') }} as city
left join restaurant_stats as stats using (city_id)
left join {{ ref('country') }} as country using (country_code)
where stats.city_id is not null
    or (
        city.country_code in ('{{ var("traditional_country_codes") | join("', '") }}')
        and coalesce(city.feature_code, '') not in ('PPLX', 'PPLH', 'PPLQ', 'PPLW', 'PPLCH')
    )
