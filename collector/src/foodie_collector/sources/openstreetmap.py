"""OpenStreetMap restaurants and municipality boundaries via the Overpass API.

Data © OpenStreetMap contributors (ODbL). Collection is country-wide: one request per country
for traditional restaurants and one for municipality boundaries. Use the public Overpass
instance only for these modest, infrequent requests; a busy server answers 429/504 and the
client backs off.
"""

import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from foodie_collector.http import request_with_retries
from foodie_collector.models import ParseResult, Rejection
from foodie_collector.traditional import TraditionalRule, UnsupportedCountryError

OSM_TYPES = frozenset({"node", "way", "relation"})

# OSM admin_level of a municipality in each supported country
# (https://wiki.openstreetmap.org/wiki/Tag:boundary=administrative#Country_specific_values).
MUNICIPALITY_ADMIN_LEVELS: dict[str, int] = {
    "PT": 7,  # concelho
    "ES": 8,  # municipio
    "IT": 8,  # comune
    "FR": 8,  # commune
    "GR": 7,  # δήμος (Kallikratis municipality)
    "BR": 8,  # município
}

_COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")


class OverpassError(RuntimeError):
    """Overpass answered but reported a runtime error (e.g. query timeout or out of memory)."""


def municipality_admin_level(country_code: str) -> int:
    level = MUNICIPALITY_ADMIN_LEVELS.get(country_code.upper())
    if level is None:
        supported = ", ".join(sorted(MUNICIPALITY_ADMIN_LEVELS))
        raise UnsupportedCountryError(
            f"No municipality admin_level for country {country_code!r} (supported: {supported}); "
            "add one in foodie_collector/sources/openstreetmap.py"
        )
    return level


def _header(timeout_seconds: int, max_size_bytes: int, country_code: str) -> str:
    if not _COUNTRY_CODE.match(country_code):
        raise ValueError(f"expected an upper-case ISO 3166-1 alpha-2 code, got {country_code!r}")
    return (
        f"[out:json][timeout:{timeout_seconds}][maxsize:{max_size_bytes}];\n"
        f'area["ISO3166-1"="{country_code}"]["admin_level"="2"]["boundary"="administrative"]->.country;\n'
    )


def build_restaurant_query(
    country_code: str, timeout_seconds: int, max_size_bytes: int, rule: TraditionalRule
) -> str:
    """Overpass QL for the traditional restaurants of a whole country.

    The union matches restaurants whose `cuisine` list contains one of the rule's cuisines, or
    whose `name` contains one of its keywords (both case-insensitive). Overpass removes
    duplicates from the union. Ways and relations get a `center` point.
    """
    cuisines = "|".join(rule.cuisines)
    keywords = "|".join(rule.name_keywords)
    return (
        _header(timeout_seconds, max_size_bytes, country_code) + "(\n"
        f'  nwr["amenity"="restaurant"]["cuisine"~"(^|;) *({cuisines}) *(;|$)",i](area.country);\n'
        f'  nwr["amenity"="restaurant"]["name"~"{keywords}",i](area.country);\n'
        ");\n"
        "out center;"
    )


def build_municipality_query(
    country_code: str, timeout_seconds: int, max_size_bytes: int, admin_level: int
) -> str:
    """Overpass QL for the municipality boundary relations of a country, with member geometry."""
    return (
        _header(timeout_seconds, max_size_bytes, country_code)
        + f'relation["boundary"="administrative"]["admin_level"="{admin_level}"](area.country);\n'
        "out geom;"
    )


def parse_boundaries(elements: list[dict[str, Any]], country_code: str) -> ParseResult:
    """Convert Overpass boundary relations (`out geom`) to raw.osm_boundaries records.

    Members are kept as Overpass returns them (ways carry their coordinates); dbt assembles the
    polygons. Relations without an id or without any way geometry cannot be used and are rejected.
    """
    result = ParseResult()
    for element in elements:
        osm_id = element.get("id")
        record_id = f"{element.get('type')}/{osm_id}"
        if element.get("type") != "relation" or not isinstance(osm_id, int):
            result.rejections.append(Rejection(record_id, "invalid_osm_identity", element))
            continue
        members = element.get("members") or []
        if not any(member.get("type") == "way" and member.get("geometry") for member in members):
            result.rejections.append(Rejection(record_id, "missing_geometry", element))
            continue
        tags = element.get("tags") or {}
        try:
            admin_level = int(tags["admin_level"]) if "admin_level" in tags else None
        except ValueError:
            admin_level = None
        result.records.append(
            {
                "osm_id": osm_id,
                "country_code": country_code,
                "admin_level": admin_level,
                "tags": tags,
                "members": members,
            }
        )
    return result


def parse_elements(elements: list[dict[str, Any]]) -> ParseResult:
    """Convert Overpass elements to raw.osm_restaurants records.

    Nodes carry lat/lon; ways and relations carry a `center` from `out center`. Elements without
    usable coordinates or identity are rejected rather than silently dropped. Missing names are
    kept: raw stays close to the source and dbt decides what is usable.
    """
    result = ParseResult()
    for element in elements:
        osm_type, osm_id = element.get("type"), element.get("id")
        record_id = f"{osm_type}/{osm_id}"
        if osm_type not in OSM_TYPES or not isinstance(osm_id, int):
            result.rejections.append(Rejection(record_id, "invalid_osm_identity", element))
            continue
        point = element if osm_type == "node" else element.get("center") or {}
        latitude, longitude = point.get("lat"), point.get("lon")
        if not isinstance(latitude, int | float) or not isinstance(longitude, int | float):
            result.rejections.append(Rejection(record_id, "missing_coordinates", element))
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            result.rejections.append(Rejection(record_id, "invalid_coordinates", element))
            continue
        result.records.append(
            {
                "osm_type": osm_type,
                "osm_id": osm_id,
                "latitude": float(latitude),
                "longitude": float(longitude),
                "tags": element.get("tags") or {},
            }
        )
    return result


class OverpassClient:
    def __init__(
        self,
        client: httpx.Client,
        url: str,
        query_timeout_seconds: int,
        max_size_bytes: int,
        max_attempts: int,
        backoff_seconds: float,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.client = client
        self.url = url
        self.query_timeout_seconds = query_timeout_seconds
        self.max_size_bytes = max_size_bytes
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep

    def fetch_restaurants(self, country_code: str, rule: TraditionalRule) -> list[dict[str, Any]]:
        return self._elements(
            build_restaurant_query(country_code, self.query_timeout_seconds, self.max_size_bytes, rule)
        )

    def fetch_municipalities(self, country_code: str, admin_level: int) -> list[dict[str, Any]]:
        return self._elements(
            build_municipality_query(
                country_code, self.query_timeout_seconds, self.max_size_bytes, admin_level
            )
        )

    def _elements(self, query: str) -> list[dict[str, Any]]:
        response = request_with_retries(
            self.client,
            "POST",
            self.url,
            data={"data": query},
            # Overpass may run up to the query timeout; allow for queueing and the download.
            timeout=self.query_timeout_seconds + 60,
            max_attempts=self.max_attempts,
            backoff_seconds=self.backoff_seconds,
            sleep=self.sleep,
        )
        payload = response.json()
        remark = payload.get("remark") or ""
        if "error" in remark.lower():
            raise OverpassError(remark)
        return payload.get("elements", [])
