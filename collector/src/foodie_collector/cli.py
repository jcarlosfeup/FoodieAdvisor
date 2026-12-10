"""foodie-collect: command-line entry point for the ingestion jobs.

foodie-collect cities [--refresh]
foodie-collect boundaries --country PT [--country ES]
foodie-collect restaurants --country PT [--country ES]

Run cities first, then boundaries and restaurants for each country, then `dbt build`.
"""

import argparse
import logging
import sys
import time
from collections.abc import Callable

from foodie_collector.http import build_client
from foodie_collector.ingestion.collect_boundaries import collect_boundaries
from foodie_collector.ingestion.collect_cities import collect_cities, collect_countries
from foodie_collector.ingestion.collect_restaurants import collect_restaurants
from foodie_collector.settings import CollectorSettings
from foodie_collector.sources.geonames import GeoNamesDownloader
from foodie_collector.sources.openstreetmap import OverpassClient, municipality_admin_level
from foodie_collector.traditional import UnsupportedCountryError, traditional_rule
from foodie_common.db import make_engine
from foodie_common.logging import configure_logging

logger = logging.getLogger("foodie_collector")


def parse_country_argument(value: str) -> str:
    code = value.strip().upper()
    if len(code) != 2 or not code.isalpha():
        raise argparse.ArgumentTypeError(f"expected an ISO 3166-1 alpha-2 country code, got {value!r}")
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="foodie-collect", description="FoodieAdvisor ingestion jobs")
    parser.add_argument("--log-level", default="INFO")
    commands = parser.add_subparsers(dest="command", required=True)

    cities = commands.add_parser("cities", help="load GeoNames countries and cities into raw")
    cities.add_argument(
        "--refresh", action="store_true", help="re-download files instead of using data/ cache"
    )

    for name, help_text in (
        ("boundaries", "load a country's OSM municipality boundaries into raw"),
        ("restaurants", "load a country's traditional OSM restaurants into raw"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument(
            "--country", action="append", required=True, type=parse_country_argument, metavar="CC",
            help="ISO country code with a traditional-restaurant rule, e.g. PT (repeatable)",
        )  # fmt: skip
    return parser


def _run_cities(settings: CollectorSettings, args: argparse.Namespace) -> int:
    engine = make_engine(settings)
    with build_client(settings.http_user_agent, settings.http_timeout_seconds) as client:
        downloader = GeoNamesDownloader(
            client,
            settings.geonames_base_url,
            settings.data_dir / "geonames",
            settings.http_max_attempts,
            settings.http_backoff_seconds,
        )
        collect_countries(engine, downloader, args.refresh)
        collect_cities(engine, downloader, settings.geonames_cities_file, args.refresh)
    return 0


def _run_osm(settings: CollectorSettings, args: argparse.Namespace) -> int:
    countries: list[str] = list(dict.fromkeys(args.country))
    try:
        for country in countries:  # fail fast, before any request, for unsupported countries
            traditional_rule(country)
            municipality_admin_level(country)
    except UnsupportedCountryError as error:
        logger.error(str(error))
        return 2
    engine = make_engine(settings)
    failures = 0
    with build_client(settings.http_user_agent, settings.http_timeout_seconds) as client:
        overpass = OverpassClient(
            client,
            settings.overpass_url,
            settings.overpass_query_timeout_seconds,
            settings.overpass_max_size_bytes,
            settings.http_max_attempts,
            settings.http_backoff_seconds,
        )
        collect: Callable = collect_boundaries if args.command == "boundaries" else collect_restaurants
        for index, country in enumerate(countries):
            if index:
                time.sleep(settings.overpass_request_delay_seconds)
            try:
                collect(engine, overpass, country)
            except Exception:  # already logged and recorded as a failed run; continue with others
                failures += 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.log_level)
    settings = CollectorSettings()
    if args.command == "cities":
        return _run_cities(settings, args)
    return _run_osm(settings, args)


if __name__ == "__main__":
    sys.exit(main())
