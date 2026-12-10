"""Load a country's OpenStreetMap municipality boundaries into raw.osm_boundaries."""

from typing import Protocol

from sqlalchemy import Engine

from foodie_collector.ingestion.raw_loader import OSM_BOUNDARIES, deduplicate, load_records
from foodie_collector.ingestion.runs import RunStats, record_rejections, tracked_run
from foodie_collector.sources.openstreetmap import municipality_admin_level, parse_boundaries

SOURCE = "osm_overpass_boundaries"


class BoundarySource(Protocol):
    def fetch_municipalities(self, country_code: str, admin_level: int) -> list[dict]: ...


def collect_boundaries(engine: Engine, source: BoundarySource, country_code: str) -> RunStats:
    """One country-wide run of municipality boundaries, used by dbt to assign restaurants to cities."""
    country_code = country_code.upper()
    admin_level = municipality_admin_level(country_code)  # fails before a run is recorded
    parameters = {"scope": "country", "country_code": country_code, "admin_level": admin_level}
    with tracked_run(engine, SOURCE, country_code, parameters) as stats:
        elements = source.fetch_municipalities(country_code, admin_level)
        parsed = parse_boundaries(elements, country_code)
        records, duplicates = deduplicate(OSM_BOUNDARIES, parsed.records)
        with engine.begin() as connection:
            stats.add(load_records(connection, OSM_BOUNDARIES, stats.run_id, records))
            stats.rejected = record_rejections(
                connection, stats.run_id, SOURCE, parsed.rejections + duplicates
            )
        stats.received = len(elements)
    return stats
