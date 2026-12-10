-- OpenStreetMap municipality boundaries (boundary=administrative relations at each country's
-- municipality admin_level) from Overpass `out geom` (ODbL). Members are stored as returned:
-- way members carry their coordinates, and dbt assembles them into polygons (core.municipality).
-- Same metadata columns as the other raw tables (see 02_raw_tables.sql).
CREATE TABLE IF NOT EXISTS raw.osm_boundaries (
    osm_id BIGINT PRIMARY KEY,
    country_code TEXT NOT NULL,
    admin_level INTEGER,
    tags JSONB NOT NULL DEFAULT '{}'::jsonb,
    members JSONB NOT NULL DEFAULT '[]'::jsonb,
    _payload_hash TEXT NOT NULL,
    _run_id UUID NOT NULL REFERENCES raw.ingestion_runs (run_id),
    _first_loaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    _loaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    _last_seen_run_id UUID NOT NULL REFERENCES raw.ingestion_runs (run_id),
    _last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_osm_boundaries_country ON raw.osm_boundaries (country_code);
