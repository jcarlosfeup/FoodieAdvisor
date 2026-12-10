import json
from pathlib import Path

import httpx
import pytest

from foodie_collector.sources.openstreetmap import (
    MUNICIPALITY_ADMIN_LEVELS,
    OverpassClient,
    OverpassError,
    build_municipality_query,
    build_restaurant_query,
    municipality_admin_level,
    parse_boundaries,
    parse_elements,
)
from foodie_collector.traditional import (
    TRADITIONAL_RULES,
    TraditionalRule,
    UnsupportedCountryError,
    traditional_rule,
)

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "overpass_porto.json").read_text())
PT = traditional_rule("PT")


def overpass_client(handler, sleeps=None, max_attempts=3):
    sleeps = sleeps if sleeps is not None else []
    return OverpassClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        "https://overpass.test/api/interpreter",
        query_timeout_seconds=25,
        max_size_bytes=1000,
        max_attempts=max_attempts,
        backoff_seconds=1.0,
        sleep=sleeps.append,
    )


def test_restaurant_query_selects_the_whole_country_with_limits_and_center_output():
    query = build_restaurant_query("PT", 25, 1000, PT)
    assert query.startswith("[out:json][timeout:25][maxsize:1000];")
    assert 'area["ISO3166-1"="PT"]["admin_level"="2"]["boundary"="administrative"]->.country;' in query
    assert query.count("(area.country)") == 2
    assert query.endswith("out center;")


def test_restaurant_query_unions_traditional_cuisines_and_name_keywords():
    query = build_restaurant_query("PT", 25, 1000, PT)
    assert '["cuisine"~"(^|;) *(portuguese|francesinha|regional|local) *(;|$)",i]' in query
    assert '["name"~"tasca|tasquinha|taberna|adega|casa de pasto",i]' in query
    assert query.count('nwr["amenity"="restaurant"]') == 2


def test_restaurant_query_follows_the_country_rule():
    rule = TraditionalRule("XX", national_cuisines=("testish",), name_keywords=("casa",))
    query = build_restaurant_query("XX", 25, 1000, rule)
    assert "(testish|regional|local)" in query
    assert '["name"~"casa",i]' in query


@pytest.mark.parametrize("code", ["pt", "PRT", 'P"', ""])
def test_queries_reject_anything_but_an_upper_case_country_code(code):
    with pytest.raises(ValueError, match="ISO 3166-1"):
        build_restaurant_query(code, 25, 1000, PT)


def test_municipality_query_asks_for_admin_relations_with_geometry():
    query = build_municipality_query("PT", 25, 1000, 7)
    assert 'relation["boundary"="administrative"]["admin_level"="7"](area.country);' in query
    assert query.endswith("out geom;")


def test_every_supported_country_has_a_municipality_level():
    assert set(MUNICIPALITY_ADMIN_LEVELS) == set(TRADITIONAL_RULES)
    assert municipality_admin_level("pt") == 7
    with pytest.raises(UnsupportedCountryError, match="US"):
        municipality_admin_level("US")


def boundary(osm_id, members, **tags):
    return {"type": "relation", "id": osm_id, "tags": {"admin_level": "7", **tags}, "members": members}


SQUARE = [{"lat": 0, "lon": 0}, {"lat": 0, "lon": 1}, {"lat": 1, "lon": 1}, {"lat": 0, "lon": 0}]


def test_parse_boundaries_keeps_tags_members_and_country():
    members = [
        {"type": "way", "ref": 1, "role": "outer", "geometry": SQUARE},
        {"type": "node", "ref": 2, "role": "admin_centre", "lat": 0.5, "lon": 0.5},
    ]
    result = parse_boundaries([boundary(10, members, name="Porto")], "PT")
    assert result.rejections == []
    assert result.records == [
        {
            "osm_id": 10,
            "country_code": "PT",
            "admin_level": 7,
            "tags": {"admin_level": "7", "name": "Porto"},
            "members": members,
        }
    ]


def test_parse_boundaries_rejects_bad_identity_and_missing_geometry():
    elements = [
        {"type": "way", "id": 1},
        {"type": "relation", "tags": {}},
        boundary(3, [{"type": "node", "ref": 9, "lat": 1, "lon": 1}]),
        boundary(4, [{"type": "way", "ref": 9, "role": "outer", "geometry": []}]),
    ]
    reasons = [(r.source_record_id, r.reason) for r in parse_boundaries(elements, "PT").rejections]
    assert reasons == [
        ("way/1", "invalid_osm_identity"),
        ("relation/None", "invalid_osm_identity"),
        ("relation/3", "missing_geometry"),
        ("relation/4", "missing_geometry"),
    ]


def test_parse_boundaries_tolerates_a_non_numeric_admin_level():
    members = [{"type": "way", "ref": 1, "role": "outer", "geometry": SQUARE}]
    [record] = parse_boundaries([boundary(5, members, admin_level="7;8")], "PT").records
    assert record["admin_level"] is None


def test_parse_elements_uses_node_coordinates_and_way_or_relation_center():
    result = parse_elements(FIXTURE["elements"])
    by_id = {(r["osm_type"], r["osm_id"]): r for r in result.records}

    assert by_id[("node", 101)]["latitude"] == 41.1455
    assert by_id[("node", 101)]["tags"]["cuisine"] == "portuguese;regional"
    assert by_id[("way", 202)]["longitude"] == -8.6080
    assert ("relation", 303) in by_id


def test_parse_elements_keeps_unnamed_records_with_empty_tags():
    result = parse_elements(FIXTURE["elements"])
    unnamed = next(r for r in result.records if r["osm_id"] == 404)
    assert unnamed["tags"] == {}


def test_parse_elements_rejects_missing_and_invalid_coordinates():
    result = parse_elements(FIXTURE["elements"])
    reasons = {r.source_record_id: r.reason for r in result.rejections}
    assert reasons == {"way/505": "missing_coordinates", "node/606": "invalid_coordinates"}
    assert len(result.records) == 4


def test_parse_elements_rejects_unknown_identity():
    result = parse_elements(
        [{"type": "area", "id": 1, "lat": 1, "lon": 1}, {"type": "node", "lat": 1, "lon": 1}]
    )
    assert [r.reason for r in result.rejections] == ["invalid_osm_identity", "invalid_osm_identity"]


def test_client_posts_query_and_returns_elements():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        return httpx.Response(200, json=FIXTURE)

    elements = overpass_client(handler).fetch_restaurants("PT", PT)

    assert len(elements) == len(FIXTURE["elements"])
    assert seen["body"].startswith("data=")


def test_client_fetches_municipalities_with_the_boundary_query():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = httpx.QueryParams(request.content.decode())["data"]
        return httpx.Response(200, json={"elements": [boundary(1, [])]})

    elements = overpass_client(handler).fetch_municipalities("PT", 7)

    assert [element["id"] for element in elements] == [1]
    assert seen["body"] == build_municipality_query("PT", 25, 1000, 7)


def test_client_retries_rate_limits_and_gateway_errors_with_backoff():
    responses = iter([httpx.Response(429), httpx.Response(504), httpx.Response(200, json={"elements": []})])
    sleeps = []

    elements = overpass_client(lambda request: next(responses), sleeps).fetch_restaurants("PT", PT)

    assert elements == []
    assert sleeps == [1.0, 2.0]


def test_client_honours_retry_after_header():
    responses = iter([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={})])
    sleeps = []
    overpass_client(lambda request: next(responses), sleeps).fetch_restaurants("PT", PT)
    assert sleeps == [7.0]


def test_client_retries_transport_errors_then_gives_up():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectTimeout("timed out", request=request)

    sleeps = []
    with pytest.raises(httpx.ConnectTimeout):
        overpass_client(handler, sleeps, max_attempts=3).fetch_restaurants("PT", PT)
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]


def test_client_does_not_retry_bad_requests():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(400, text="parse error")

    with pytest.raises(httpx.HTTPStatusError):
        overpass_client(handler).fetch_restaurants("PT", PT)
    assert len(calls) == 1


def test_client_raises_on_overpass_runtime_error_remark():
    payload = {
        "elements": [],
        "remark": 'runtime error: Query timed out in "query" at line 2 after 26 seconds.',
    }
    with pytest.raises(OverpassError, match="timed out"):
        overpass_client(lambda request: httpx.Response(200, json=payload)).fetch_restaurants("PT", PT)
