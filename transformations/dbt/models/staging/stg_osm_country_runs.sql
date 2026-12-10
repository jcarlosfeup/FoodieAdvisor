-- Latest successful country-wide OpenStreetMap run per country and dataset: `restaurants`
-- (traditional restaurants) or `boundaries` (municipality boundaries). Older per-city box runs
-- (no `scope` parameter) are ignored, so the restaurants they landed are no longer current.
with runs as (
    select * from {{ source('raw', 'ingestion_runs') }}
    where source in ('osm_overpass', 'osm_overpass_boundaries')
      and status = 'succeeded'
      and parameters ->> 'scope' = 'country'
)

select distinct on (source, parameters ->> 'country_code')
    run_id,
    case source when 'osm_overpass' then 'restaurants' else 'boundaries' end as dataset,
    parameters ->> 'country_code' as country_code,
    started_at
from runs
order by source, parameters ->> 'country_code', started_at desc
