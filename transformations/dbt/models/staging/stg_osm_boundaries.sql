-- OSM municipality boundary relations. Members (with way coordinates) stay JSON here; the
-- polygons are assembled in core.municipality (geometry columns live only in core and mart).
with source as (
    select * from {{ source('raw', 'osm_boundaries') }}
)

select
    osm_id as municipality_id,
    country_code,
    admin_level,
    nullif(btrim(tags ->> 'name'), '') as name,
    tags,
    members,
    _last_seen_run_id as last_seen_run_id
from source
