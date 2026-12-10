{{ config(indexes=[
    {'columns': ['geom'], 'type': 'gist'},
    {'columns': ['country_code']},
]) }}

-- Municipalities from the latest successful boundary run of each country: the polygon built
-- from the relation's member ways, and the GeoNames place that represents it in the app.
-- Data © OpenStreetMap contributors (ODbL).
with boundaries as (
    select boundaries.*
    from {{ ref('stg_osm_boundaries') }} as boundaries
    join {{ ref('stg_osm_country_runs') }} as runs
        on runs.dataset = 'boundaries'
        and runs.run_id = boundaries.last_seen_run_id
),

member_lines as (
    select
        boundaries.municipality_id,
        st_makeline(array(
            select st_setsrid(st_makepoint((point ->> 'lon')::float, (point ->> 'lat')::float), 4326)
            from jsonb_array_elements(member -> 'geometry') with ordinality as points (point, position)
            where point ->> 'lat' is not null
            order by position
        )) as line
    from boundaries
    cross join lateral jsonb_array_elements(boundaries.members) as member
    where member ->> 'type' = 'way'
      and jsonb_typeof(member -> 'geometry') = 'array'
      and jsonb_array_length(member -> 'geometry') >= 2
),

-- Union nodes and dissolves the ways; BuildArea turns the closed rings into polygons, with
-- inner rings as holes. Relations whose ways do not close yield no area and are dropped.
areas as (
    select
        municipality_id,
        st_multi(st_collectionextract(st_makevalid(st_buildarea(st_unaryunion(st_collect(line)))), 3))
            as geom
    from member_lines
    group by municipality_id
),

-- The place that stands for the municipality: same name first (Porto, Sintra), then the most
-- important administrative seat (capital > region seat > municipality seat > ...), then the
-- largest. GeoNames neighbourhoods are never chosen, so a city is never split into them.
main_city as (
    select distinct on (areas.municipality_id)
        areas.municipality_id,
        city.city_id
    from areas
    join boundaries using (municipality_id)
    join {{ ref('city') }} as city
        on city.country_code = boundaries.country_code
        and st_covers(areas.geom, st_setsrid(st_makepoint(city.longitude, city.latitude), 4326))
    where coalesce(city.feature_code, '') not in ('{{ var("non_city_feature_codes") | join("', '") }}')
    order by
        areas.municipality_id,
        coalesce(lower(city.name) = lower(boundaries.name) or lower(city.asciiname) = lower(boundaries.name), false)
            desc,
        case city.feature_code
            when 'PPLC' then 0
            when 'PPLA' then 1
            when 'PPLA2' then 2
            when 'PPLA3' then 3
            when 'PPLA4' then 4
            when 'PPLA5' then 5
            else 6
        end,
        city.population desc nulls last,
        city.city_id
)

select
    boundaries.municipality_id,
    boundaries.name,
    boundaries.country_code,
    boundaries.admin_level,
    main_city.city_id as main_city_id,
    areas.geom::geometry(multipolygon, 4326) as geom
from boundaries
join areas using (municipality_id)
left join main_city using (municipality_id)
where not st_isempty(areas.geom)
