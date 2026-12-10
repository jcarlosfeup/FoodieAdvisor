"""Load a country's traditional OpenStreetMap restaurants into raw.osm_restaurants."""

from typing import Protocol

from sqlalchemy import Engine

from foodie_collector.ingestion.raw_loader import OSM_RESTAURANTS, deduplicate, load_records
from foodie_collector.ingestion.runs import RunStats, record_rejections, tracked_run
from foodie_collector.sources.openstreetmap import parse_elements
from foodie_collector.traditional import TraditionalRule, traditional_rule

SOURCE = "osm_overpass"


class RestaurantSource(Protocol):
    def fetch_restaurants(self, country_code: str, rule: TraditionalRule) -> list[dict]: ...


def collect_restaurants(engine: Engine, source: RestaurantSource, country_code: str) -> RunStats:
    """One country-wide run. dbt treats the restaurants this run saw as the country's current set."""
    country_code = country_code.upper()
    rule = traditional_rule(country_code)  # fails before a run is recorded
    parameters = {
        "scope": "country",
        "country_code": country_code,
        "traditional_rule": rule.as_parameters(),
    }
    with tracked_run(engine, SOURCE, country_code, parameters) as stats:
        elements = source.fetch_restaurants(country_code, rule)
        parsed = parse_elements(elements)
        records, duplicates = deduplicate(OSM_RESTAURANTS, parsed.records)
        with engine.begin() as connection:
            stats.add(load_records(connection, OSM_RESTAURANTS, stats.run_id, records))
            stats.rejected = record_rejections(
                connection, stats.run_id, SOURCE, parsed.rejections + duplicates
            )
        stats.received = len(elements)
    return stats
